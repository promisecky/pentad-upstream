"""进攻策略缓冲带的换仓节点回填: 从 CORE_ANCHOR 起每 5 个交易日一个节点。

节点本身就是换仓日, 持仓带到下一节点(缓冲带: 排名仍在前 15 就继续持有)。
正式口径在节点日收盘做决定: 只用严格早于信号日的 T-1 份额计算策略分与目标,
不读取信号日份额(当日份额 T+1 才发布)。排名和目标在同一时点确定, 周四下午即可执行。

core 与防御独立计算（v7）: 防御活跃或触发时, core 不再排除防御排名/持仓，也不在
周中强换；core 只按自己的 5 日节点和相对流动性运行。防御策略仍按自己的状态机
运行，正常期沿用 core（这是防御策略的定义，不是排除规则）。

回填从锚点走完全程以保证持仓状态连续, 只落 [start, end] 内的决策;
行情/份额只加载一次, 逐决策切片。不计交易成本。
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any, Callable

from domains.scoring import features
from domains.scoring.core import data as core_data
from domains.scoring.core import decisions as core_decisions
from domains.scoring.core import rebalance
from domains.scoring.core import score as core
from domains.scoring.core import store as core_store

# 持久化规则标识：改名会让历史节点全部被判为旧规则并触发全量重算，故保留；
# 代码/接口/展示统一称进攻策略（attack）。
RULE_VERSION = "core8-t1-v8"
KEEP_TOP = 20  # 页面展示前 20; 持仓即使排名掉队也强制保留

ProgressFn = Callable[[int, int, str], None]
BasketFn = Callable[[sqlite3.Connection, str], tuple[dict[str, float], dict[str, Any]]]


def _row(
    row: dict[str, Any],
    held: bool,
    action: str,
    pre_rank: int | None = None,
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
        "excluded": False,
    }


def _picks(
    scored: list[dict[str, Any]],
    target: list[str],
    held_prev: list[str],
    pre_rank: dict[str, int] | None = None,
    details: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """持仓(hold/buy) + 本次卖出(sell) + 评分前 20(rank, 已列的跳过)。

    `details` 可传全量评分，用于给已跌出相对流动性候选池的旧持仓补 sell 行。
    """
    ranked_details = {r["code"]: r for r in scored}
    all_details = ranked_details | {r["code"]: r for r in (details or [])}
    pre = pre_rank or {}
    target_set, prev_set = set(target), set(held_prev)
    picks = [
        _row(
            ranked_details.get(c) or all_details[c],
            True,
            "hold" if c in prev_set else "buy",
            pre.get(c),
        )
        for c in target
        if c in ranked_details or c in all_details
    ]
    picks += [
        _row(all_details[c], False, "sell", pre.get(c))
        for c in held_prev
        if c not in target_set and c in all_details
    ]
    listed = target_set | prev_set
    picks += [
        _row(r, False, "rank", pre.get(r["code"]))
        for r in scored[:KEEP_TOP]
        if r["code"] not in listed
    ]
    return picks


def _next_node(calendar: list[str], signal: str) -> str | None:
    return rebalance.next_rebalance(calendar, signal)


def _resume_holdings(conn: sqlite3.Connection, start: str, anchor: str) -> list[str] | None:
    """增量重算的初始持仓：取 start 前最近一次合并决策；没有则退回全程。"""
    if start <= anchor:
        return []
    rows = [row for row in core_decisions.decisions(conn, end=start) if row["date"] < start]
    if not rows:
        return None
    return [p["code"] for p in rows[-1]["holdings"]]


def _stale_rule(conn: sqlite3.Connection, start: str, end: str) -> bool:
    return any(row.get("rule_version") != RULE_VERSION for row in core_store.list_nodes(conn, start, end))


def _write_node(
    conn: sqlite3.Connection,
    signal: str,
    next_node: str | None,
    scored: list[dict[str, Any]],
    held: list[str],
    target: list[str],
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
            "excluded": [],
            "exclusion_basis": None,
        },
        _picks(scored, target, held, pre, details=details),
    )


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
    """回填 [start, end] 内的 core 节点; core 独立于防御。

    basket_fn/plan 仅为旧调用方兼容保留，不再参与 core 计算。
    """
    core_store.ensure_schema(conn)
    calendar = features.trading_days(conn)
    if not calendar:
        return {"nodes": 0, "written": 0, "overrides": 0}
    end = end or calendar[-1]
    all_nodes = rebalance.rebalance_nodes(calendar, core.CORE_ANCHOR, end)
    if not all_nodes:
        return {"nodes": 0, "written": 0, "overrides": 0}

    # start 之后的节点才重算；更早节点用已有决策提供 held，不再逐节点评分。
    # 只有空库/规则版本过期/找不到前置决策时才退回锚点全量。
    requested = start or core.CORE_ANCHOR
    if full or _stale_rule(conn, requested, end):
        requested = core.CORE_ANCHOR
    held = _resume_holdings(conn, requested, core.CORE_ANCHOR)
    if held is None:
        requested = core.CORE_ANCHOR
        held = []
    nodes = [node for node in all_nodes if node >= requested]
    if not nodes:
        return {"nodes": 0, "written": 0, "overrides": 0}

    # 只加载从第一个待重算节点起的 270 日窗口；不再从 2015 起加载全历史。
    ctx = core_data.load_context(conn, nodes[0], load_end=end)
    written: list[str] = []
    for signal in nodes:
        full_scored = core_data.score_signal(
            ctx, signal, min_aum, shares_before=True,
            min_amount_yi=None, relative_liquidity=False,
        )
        scored = core_data.score_signal(ctx, signal, min_aum, shares_before=True)
        if not scored:
            # 交易日历含未来日期, 尾部还没有行情: 不落空决策, 持仓延续。
            continue
        target = rebalance.rebalance(held, [r["code"] for r in scored])
        _write_node(
            conn, signal, _next_node(calendar, signal), scored, held, target, min_aum,
            details=full_scored,
        )
        written.append(signal)
        if on_progress:
            on_progress(len(written), len(nodes), f"{signal} 持仓 {len(target)} 只")
        held = target

    core_store.prune_nodes(conn, requested, end, written)
    # v7 起 core 不再写防御联动 override; 同时清理历史 v3-v6 遗留。
    core_store.prune_overrides(conn, requested, end, [])
    return {
        "nodes": len(nodes),
        "written": len(written),
        "overrides": 0,
        "start": written[0] if written else None,
        "end": written[-1] if written else None,
    }


def heal_overrides(
    conn: sqlite3.Connection,
    end: str | None = None,
    basket_fn: BasketFn | None = None,
    plan: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """core 独立于防御后不再需要强换 override; 清理历史遗留并返回空缺口。"""
    end = end or str(conn.execute("SELECT MAX(date) FROM etf_daily").fetchone()[0])[:10]
    core_store.prune_overrides(conn, core.CORE_ANCHOR, end, [])
    return {"healed": 0, "missing": [], "orphans": []}


def rebuild_node(
    conn: sqlite3.Connection,
    signal: str,
    min_aum: float = features.DEFAULT_MIN_AUM_YI,
    basket_fn: BasketFn | None = None,
) -> dict[str, Any]:
    """单节点重算: 用 T-1 份额重新计算排名与目标; 不受防御影响。"""
    core_store.ensure_schema(conn)
    calendar = features.trading_days(conn)
    ctx = core_data.load_context(conn, signal)
    held_prev = [p["code"] for p in core_decisions.holdings_before(conn, signal)]
    full_scored = core_data.score_signal(
        ctx, signal, min_aum, shares_before=True,
        min_amount_yi=None, relative_liquidity=False,
    )
    scored = core_data.score_signal(ctx, signal, min_aum, shares_before=True)
    if not scored:
        return {"signal_date": signal, "written": False, "reason": "节点日无评分"}
    target = rebalance.rebalance(held_prev, [r["code"] for r in scored])
    _write_node(
        conn, signal, _next_node(calendar, signal), scored, held_prev, target, min_aum,
        details=full_scored,
    )
    return {
        "signal_date": signal,
        "written": True,
        "holdings": len(target),
        "excluded": 0,
        "scored": len(scored),
    }
