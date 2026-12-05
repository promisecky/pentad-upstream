"""core8 缓冲带的换仓节点回填: 从 CORE_ANCHOR 起每 5 个交易日一个节点。

节点本身就是换仓日, 持仓带到下一节点(缓冲带: 排名仍在前 15 就继续持有)。
正式口径在节点日收盘做决定: 只用严格早于信号日的 T-1 份额计算策略分与目标,
不读取信号日份额(当日份额 T+1 才发布)。排名和目标在同一时点确定, 周四下午即可执行。

防御联动: 防御活跃日 core 不得持有防御当日候选池内的 ETF（不只是实际持仓）。
- 防御触发日(非节点)强制换出池内持仓, 写 `fitted_core_override` 并新开 core 段;
- 防御活跃的 5 日节点先剔除候选池再走缓冲带;
- 恢复节点不排除上一候选池(防御收盘卖出, core 同日收盘可买回)。

回填从锚点走完全程以保证持仓状态连续, 只落 [start, end] 内的决策;
行情/份额只加载一次, 逐决策切片。不计交易成本。
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any, Callable

from ops import defense_plan
from pages.daily.review import execution
from services.scoring import features
from services.scoring.core import data as core_data
from services.scoring.core import decisions as core_decisions
from services.scoring.core import rebalance
from services.scoring.core import score as core
from services.scoring.core import store as core_store

RULE_VERSION = "core8-t1-excl-v5"
KEEP_TOP = 20  # 页面展示前 20; 持仓即使排名掉队也强制保留

ProgressFn = Callable[[int, int, str], None]
BasketFn = defense_plan.BasketFn


def _row(
    row: dict[str, Any],
    held: bool,
    action: str,
    pre_rank: int | None = None,
    excluded: bool = False,
) -> dict[str, Any]:
    return {
        "code": row["code"],
        "name": row.get("name"),
        "core_rank": row["core_rank"],
        "core_score": row["core_score"],
        "held": held,
        "action": action,
        "factors": row.get("core_factors"),
        "pre_rank": pre_rank,
        "excluded": excluded,
    }


def _rank_after_exclusion(
    scored: list[dict[str, Any]],
    banned: set[str],
) -> list[dict[str, Any]]:
    """防御活跃时先剔除防御排名，再对剩余候选重新编号；分数保持同一套六因子口径。"""
    rows = [{**row} for row in scored if row["code"] not in banned]
    for rank, row in enumerate(rows, 1):
        row["core_rank"] = rank
    return rows


def _picks(
    scored: list[dict[str, Any]],
    target: list[str],
    held_prev: list[str],
    pre_rank: dict[str, int] | None = None,
    rebought: set[str] | None = None,
    excluded: set[str] | None = None,
    details: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """持仓(hold/buy) + 本次卖出(sell) + 评分前 20(rank, 已列的跳过)。

    `scored` 是剔除防御排名后的连续排名；`details` 可传全量评分，用于给被剔除的
    旧持仓补 sell 行（否则它们不在 ranked 里，卖出记录会丢）。
    `excluded` 是防御候选池：卖出/排名行打标，页面据此提示“不可买入”。
    """
    ranked_details = {r["code"]: r for r in scored}
    all_details = ranked_details | {r["code"]: r for r in (details or [])}
    pre = pre_rank or {}
    back = rebought or set()
    banned = excluded or set()
    target_set, prev_set = set(target), set(held_prev)
    picks = [
        _row(
            ranked_details.get(c) or all_details[c],
            True,
            "hold" if c in prev_set and c not in back else "buy",
            pre.get(c),
        )
        for c in target
        if c in ranked_details or c in all_details
    ]
    picks += [
        _row(all_details[c], False, "sell", pre.get(c), excluded=c in banned)
        for c in held_prev
        if c not in target_set and c in all_details
    ]
    listed = target_set | prev_set
    picks += [
        _row(r, False, "rank", pre.get(r["code"]), excluded=r["code"] in banned)
        for r in scored[:KEEP_TOP]
        if r["code"] not in listed
    ]
    return picks


def _next_node(calendar: list[str], signal: str) -> str | None:
    return rebalance.next_rebalance(calendar, signal)


def _next_day(calendar: list[str], day: str) -> str | None:
    return execution.next_day(calendar, day)


def _equal_target(codes: list[str]) -> dict[str, float]:
    if not codes:
        return {}
    weight = round(1 / len(codes), 8)
    return {code: weight for code in codes}


def _node_target(
    held: list[str],
    ranked: list[str],
    defense_codes: set[str],
) -> tuple[list[str], list[str]]:
    """节点目标：防御活跃时先剔除候选池，再走缓冲带；恢复节点不剔除。"""
    if not defense_codes:
        return rebalance.rebalance(held, ranked), []
    return rebalance.rebalance_excluding(held, ranked, defense_codes), sorted(defense_codes)


def _forced_target(
    held: list[str],
    ranked: list[str],
    banned: set[str],
) -> tuple[list[str], list[str]]:
    """触发日强换：只卖池内持仓，不套缓冲带；空位按排名顺延池外标的。"""
    return rebalance.forced_exchange(held, ranked, banned)


def _resume_holdings(conn: sqlite3.Connection, start: str, anchor: str) -> list[str] | None:
    """增量重算的初始持仓：取 start 前最近一次合并决策；没有则退回全程。"""
    if start <= anchor:
        return []
    rows = [row for row in core_decisions.decisions(conn, end=start) if row["date"] < start]
    if not rows:
        return None
    return [p["code"] for p in rows[-1]["holdings"]]


def _stale_rule(conn: sqlite3.Connection, start: str, end: str) -> bool:
    nodes = core_store.list_nodes(conn, start, end)
    overrides = core_store.list_overrides(conn, start, end)
    return any(row.get("rule_version") != RULE_VERSION for row in [*nodes, *overrides])


def _write_node(
    conn: sqlite3.Connection,
    signal: str,
    next_node: str | None,
    scored: list[dict[str, Any]],
    held: list[str],
    target: list[str],
    excluded: list[str],
    min_aum: float,
    details: list[dict[str, Any]] | None = None,
) -> None:
    pre = {r["code"]: r["core_rank"] for r in scored}
    core_store.replace_node(
        conn,
        {
            "signal_date": signal,
            "next_rebalance": next_node,
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "rule_version": RULE_VERSION,
            "scored": len(scored),
            "min_aum_yi": min_aum,
            # 决策数据只要求 T-1 份额; 节点落库即为最终决策, 不等待 T 日份额。
            "complete": True,
            "excluded": excluded,
            "exclusion_basis": "defense_candidates" if excluded else None,
        },
        _picks(scored, target, held, pre, excluded=set(excluded), details=details),
    )


def _write_override(
    conn: sqlite3.Connection,
    calendar: list[str],
    trigger: str,
    next_node: str | None,
    scored: list[dict[str, Any]],
    held: list[str],
    target: list[str],
    basket: dict[str, float],
    candidates: list[str],
    excluded: list[str],
    min_aum: float,
    details: list[dict[str, Any]] | None = None,
) -> bool:
    effective = _next_day(calendar, trigger)
    if not effective:
        return False
    pre = {r["code"]: r["core_rank"] for r in scored}
    equity = {code: weight for code, weight in basket.items() if code != defense_plan.TREASURY}
    core_store.replace_override(
        conn,
        {
            "signal_date": trigger,
            "trigger_date": trigger,
            "effective_date": effective,
            "next_rebalance": next_node,
            "reason": f"defense_exclusion={trigger}",
            "defense_basket": equity,
            "candidates": candidates,
            "excluded": excluded,
            "target": _equal_target(target),
            "rule_version": RULE_VERSION,
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        },
        _picks(scored, target, held, pre, excluded=set(candidates), details=details),
    )
    return True


def rebuild(
    conn: sqlite3.Connection,
    start: str | None = None,
    end: str | None = None,
    min_aum: float = features.DEFAULT_MIN_AUM_YI,
    on_progress: ProgressFn | None = None,
    full: bool = False,
    basket_fn: BasketFn | None = None,
    plan: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """回填 [start, end] 内的节点与防御强换; start 缺省取锚点(全历史)。"""
    core_store.ensure_schema(conn)
    calendar = features.trading_days(conn)
    if not calendar:
        return {"nodes": 0, "written": 0, "overrides": 0}
    end = end or calendar[-1]
    start = start or core.CORE_ANCHOR
    nodes = rebalance.rebalance_nodes(calendar, core.CORE_ANCHOR, end)
    if not nodes:
        return {"nodes": 0, "written": 0, "overrides": 0}
    if full or _stale_rule(conn, start, end):
        start = core.CORE_ANCHOR

    # 防御候选池只依赖宏观与行情；与 defense 读模型共用同一次 walk，避免两套规则。
    plan = plan or defense_plan.walk(
        conn, start=nodes[0], end=end, basket_fn=basket_fn, keep_results=False, nodes=nodes
    )
    records = plan["records_by_day"]
    node_set = set(nodes)
    trigger_days = {
        event["event_date"]
        for event in plan["events"]
        if event["event_type"] == "defense_trigger" and event["event_date"] not in node_set
    }

    ctx = core_data.load_context(conn, nodes[0], load_end=end)
    held = _resume_holdings(conn, start, core.CORE_ANCHOR)
    resume = held is not None
    held = held or []
    timeline = sorted(node_set | trigger_days)
    written: list[str] = []
    overrides: list[str] = []
    for decision_day in timeline:
        if resume and decision_day < start:
            continue
        is_node = decision_day in node_set
        record = records.get(decision_day)
        defense_codes = defense_plan.exclusion_codes(record) if record else set()
        full_scored = core_data.score_signal(
            ctx, decision_day, min_aum, shares_before=True,
            min_amount_yi=None, relative_liquidity=False,
        )
        scored = core_data.score_signal(
            ctx, decision_day, min_aum, shares_before=True, exclude=defense_codes
        )
        if not scored:
            # 交易日历含未来日期, 尾部还没有行情: 不落空决策, 持仓延续。
            continue
        ranked = [r["code"] for r in scored]
        next_node = _next_node(calendar, decision_day)
        if is_node:
            target, excluded = _node_target(held, ranked, defense_codes)
            if decision_day >= start:
                _write_node(
                    conn, decision_day, next_node, scored, held, target, excluded, min_aum,
                    details=full_scored,
                )
                written.append(decision_day)
                if on_progress:
                    on_progress(
                        len(written), len([d for d in nodes if d >= start]),
                        f"{decision_day} 持仓 {len(target)} 只" + (f", 剔除 {len(excluded)}" if excluded else ""),
                    )
        else:
            target, overlap = _forced_target(held, ranked, defense_codes)
            if not overlap:
                continue
            if decision_day >= start and _write_override(
                conn,
                calendar,
                decision_day,
                next_node,
                scored,
                held,
                target,
                (record or {}).get("target") or {},
                sorted(defense_codes),
                overlap,
                min_aum,
                details=full_scored,
            ):
                overrides.append(decision_day)
                if on_progress:
                    on_progress(
                        len(overrides), len(trigger_days),
                        f"{decision_day} 防御联动卖 {len(overlap)} 买 {len(target) - len(held) + len(overlap)}",
                    )
        held = target

    core_store.prune_nodes(conn, start, end, written)
    core_store.prune_overrides(conn, start, end, overrides)
    return {
        "nodes": len(nodes),
        "written": len(written),
        "overrides": len(overrides),
        "start": written[0] if written else (overrides[0] if overrides else None),
        "end": written[-1] if written else (overrides[-1] if overrides else None),
    }


def heal_overrides(
    conn: sqlite3.Connection,
    end: str | None = None,
    basket_fn: BasketFn | None = None,
    plan: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """补漏：防御触发日缺 override、或 override 已不再对应触发时重算。

    close/shares 链每天都调用；正常无缺口时只做一次集合比较，不重算节点。
    """
    end = end or str(conn.execute("SELECT MAX(date) FROM etf_daily").fetchone()[0])[:10]
    calendar = features.trading_days(conn)
    nodes = rebalance.rebalance_nodes(calendar, core.CORE_ANCHOR, end)
    plan = plan or defense_plan.walk(
        conn, start=nodes[0], end=end, basket_fn=basket_fn, keep_results=False, nodes=nodes
    )
    node_set = set(plan["nodes"])
    triggers = {
        event["event_date"]
        for event in plan["events"]
        if event["event_type"] == "defense_trigger"
    }
    overrides = {row["signal_date"] for row in core_store.list_overrides(conn)}
    # 只有“触发日已持有防御候选池内标的”的触发才需要 override；无重叠的触发日永远不该有，
    # 否则每天都会把它们当缺口，整段重算。
    records = plan.get("records_by_day") or {}
    history = core_decisions.decisions(conn, end=end)

    def _held_before(day: str) -> set[str]:
        latest = None
        for row in history:
            if row["date"] >= day:
                break
            latest = row
        return {p["code"] for p in (latest["holdings"] if latest else [])}

    needed = {
        day
        for day in triggers - node_set
        if _held_before(day) & defense_plan.exclusion_codes(records.get(day))
    }
    missing = needed - overrides
    orphans = overrides - triggers - node_set
    # 最后一个交易日恰是触发日：盘中快照可能要按收盘终值重算。
    current = {end} if end in triggers and end not in node_set else set()
    stale = missing | orphans | current
    if not stale:
        return {"healed": 0, "missing": [], "orphans": []}
    result = rebuild(
        conn,
        start=min(stale),
        end=end,
        basket_fn=basket_fn,
        plan=plan,
    )
    result["healed"] = int(result.get("overrides") or 0)
    result["missing"] = sorted(missing)
    result["orphans"] = sorted(orphans)
    return result


def rebuild_node(
    conn: sqlite3.Connection,
    signal: str,
    min_aum: float = features.DEFAULT_MIN_AUM_YI,
    basket_fn: BasketFn | None = None,
) -> dict[str, Any]:
    """单节点重算: 用 T-1 份额重新计算排名与目标。

    状态取合并决策中严格早于该节点的一次决策；防御活跃时按节点篮子剔除。
    """
    core_store.ensure_schema(conn)
    calendar = features.trading_days(conn)
    ctx = core_data.load_context(conn, signal)
    held_prev = [p["code"] for p in core_decisions.holdings_before(conn, signal)]
    basket, result = defense_plan.basket_at(conn, signal, basket_fn)
    defense_codes = defense_plan.candidate_codes(result) or defense_plan.equity_codes(basket)
    full_scored = core_data.score_signal(
        ctx, signal, min_aum, shares_before=True,
        min_amount_yi=None, relative_liquidity=False,
    )
    scored = core_data.score_signal(
        ctx, signal, min_aum, shares_before=True, exclude=defense_codes
    )
    if not scored:
        return {"signal_date": signal, "written": False, "reason": "节点日无评分"}
    target, excluded = _node_target(held_prev, [r["code"] for r in scored], defense_codes)
    _write_node(
        conn, signal, _next_node(calendar, signal), scored, held_prev, target, excluded, min_aum,
        details=full_scored,
    )
    return {
        "signal_date": signal,
        "written": True,
        "holdings": len(target),
        "excluded": len(excluded),
        "scored": len(scored),
    }
