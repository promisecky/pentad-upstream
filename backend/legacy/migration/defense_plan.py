"""防御状态的纯决策链：只计算不落库，供 defense 读模型与 core 排除共用。

关键口径：
- 风险日 = `fact_macro_daily.risk_condition`，收盘确认，下一交易日生效；
- 防御锁定到下一个 core 节点；节点风险仍在 -> 换篮子，风险解除 -> 恢复 core；
- 周中允许触发，恢复只发生在节点。

core 回填只消费这里的 `records_by_day`（触发日/节点的防御目标与候选池），
`defense_live.build` 再在此基础上补账本净值与落库。
"""

from __future__ import annotations

import sqlite3
from typing import Any, Callable

from domains.strategy import defense
from domains.strategy import store as strategy_store

EPS = 1e-9
TREASURY = "511010"
BasketFn = Callable[[sqlite3.Connection, str], tuple[dict[str, float], dict[str, Any]]]


def _close(conn: sqlite3.Connection, code: str, day: str) -> float | None:
    row = conn.execute("SELECT close FROM etf_daily WHERE code=? AND date=?", (code, day)).fetchone()
    return float(row[0]) if row and row[0] is not None else None


def _core_target(conn: sqlite3.Connection, node: str) -> dict[str, float]:
    rows = strategy_store.holdings(conn, "core", node)
    target = {row["code"]: float(row["weight"]) for row in rows if float(row["weight"] or 0) > EPS}
    if target:
        return target
    picks = [
        str(row["code"])
        for row in conn.execute(
            "SELECT code FROM fitted_core_pick WHERE signal_date=? AND held=1 ORDER BY core_rank",
            (node,),
        )
    ]
    if not picks:
        return {}
    weight = 1.0 / len(picks)
    return {code: weight for code in picks}


def default_basket(conn: sqlite3.Connection, day: str) -> tuple[dict[str, float], dict[str, Any]]:
    result = defense.build_at(conn, day, with_ma60=True)
    target = {
        str(pick["code"]): float(pick["weight"])
        for pick in result.get("picks", [])
        if float(pick.get("weight") or 0) > EPS
    }
    treasury = result.get("treasury") or {}
    weight = float(treasury.get("weight") or 0)
    if weight > EPS:
        target[str(treasury["code"])] = weight
    return target, result


def basket_cache() -> BasketFn:
    """一次刷新链路内按决策日复用篮子，避免 core 与 defense 各算一遍。"""
    cache: dict[str, tuple[dict[str, float], dict[str, Any]]] = {}

    def fn(conn: sqlite3.Connection, day: str) -> tuple[dict[str, float], dict[str, Any]]:
        if day not in cache:
            cache[day] = default_basket(conn, day)
        return cache[day]

    return fn


def _trade_rows(
    conn: sqlite3.Connection,
    prev: dict[str, float],
    target: dict[str, float],
    day: str,
    reason: str,
) -> list[dict[str, Any]]:
    """节点动作只表达成分进出；同一标的的权重微调由 target 权重承载，不记为买卖。"""
    rows: list[dict[str, Any]] = []
    for code in sorted(set(prev) | set(target)):
        in_prev = code in prev
        in_target = code in target
        after = float(target.get(code, 0.0))
        if in_prev and in_target:
            action = "hold"
        elif in_target:
            action = "buy"
        else:
            action = "sell"
        rows.append(
            {
                "trade_date": day,
                "signal_date": day,
                "code": code,
                "action": action,
                "weight": round(after, 8) if action != "sell" else None,
                "price": _close(conn, code, day),
                "reason": reason,
            }
        )
    return rows


def _update_entries(
    entry_dates: dict[str, str],
    prev: dict[str, float],
    target: dict[str, float],
    day: str,
) -> None:
    for code in target:
        if code not in prev:
            entry_dates[code] = day
    for code in list(entry_dates):
        if code not in target:
            entry_dates.pop(code, None)


def _holding_rows(target: dict[str, float], entry_dates: dict[str, str], day: str) -> list[dict[str, Any]]:
    return [
        {
            "effective_date": day,
            "code": code,
            "weight": round(float(weight), 8),
            "entry_date": entry_dates.get(code, day),
        }
        for code, weight in sorted(target.items(), key=lambda item: (-item[1], item[0]))
        if float(weight) > EPS
    ]


def _effective_day(calendar: list[str], day: str) -> str | None:
    try:
        index = calendar.index(day)
    except ValueError:
        return None
    return calendar[index + 1] if index + 1 < len(calendar) else None


def walk(
    conn: sqlite3.Connection,
    start: str | None = None,
    end: str | None = None,
    basket_fn: BasketFn | None = None,
    keep_results: bool = True,
    nodes: list[str] | None = None,
) -> dict[str, Any]:
    """走完防御状态机；返回决策、事件、目标与（可选）篮子明细。

    `nodes` 供 core 全量重建使用：节点网格由日历算出，此时 DB 里还没有节点行。
    """
    end = end or str(conn.execute("SELECT MAX(date) FROM etf_daily").fetchone()[0])[:10]
    nodes_all = nodes or [
        str(row["signal_date"])[:10]
        for row in conn.execute(
            "SELECT signal_date FROM fitted_core_summary WHERE signal_date<=? ORDER BY signal_date",
            (end,),
        )
    ]
    if not nodes_all:
        return _empty(end)
    start = start or nodes_all[0]
    nodes = [node for node in nodes_all if node >= start]
    if not nodes:
        return _empty(end)
    node_set = set(nodes)
    all_calendar = [
        str(row["date"])[:10]
        for row in conn.execute(
            "SELECT date FROM trade_calendar WHERE date>=? ORDER BY date",
            (nodes[0],),
        )
    ]
    calendar = [day for day in all_calendar if day <= end]
    if not calendar:
        return _empty(end)
    risk = {
        str(row["signal_date"])[:10]: bool(row["risk_condition"])
        for row in conn.execute(
            "SELECT signal_date, risk_condition FROM fact_macro_daily WHERE signal_date>=? AND signal_date<=?",
            (nodes[0], end),
        )
    }
    basket_fn = basket_fn or default_basket
    state = "normal"
    trigger: str | None = None
    previous: dict[str, float] = {}
    entry_dates: dict[str, str] = {}
    decisions: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    states: list[dict[str, Any]] = []
    holdings: dict[str, list[dict[str, Any]]] = {}
    trades: dict[str, list[dict[str, Any]]] = {}
    rankings: dict[str, list[dict[str, Any]]] = {}
    factors: dict[str, list[dict[str, Any]]] = {}
    basket_results: dict[str, dict[str, Any]] = {}

    def record_target(
        day: str,
        target: dict[str, float],
        reason: str,
        result: dict[str, Any] | None = None,
    ) -> None:
        nonlocal previous
        _update_entries(entry_dates, previous, target, day)
        trades[day] = _trade_rows(conn, previous, target, day, reason)
        decisions.append(
            {
                "date": day,
                "effective_date": _effective_day(all_calendar, day),
                "state": state,
                "reason": reason,
                "target": dict(target),
                # 防御当日候选池：core 排除集（比实际持仓更宽），见 exclusion_codes。
                "candidates": sorted(candidate_codes(result)),
                "node_date": day if day in node_set else next((n for n in nodes if n > day), None),
                "trigger": trigger,
            }
        )
        previous = target

    def record_ranking(day: str, result: dict[str, Any] | None) -> None:
        if not result:
            return
        if keep_results:
            basket_results[day] = result
        ranking = result.get("ranking") or []
        rankings[day] = [
            {
                "rank": int(row["rank"]),
                "code": str(row["code"]),
                "score": row.get("score"),
                "source": "live",
            }
            for row in ranking
        ]
        factors[day] = [
            {
                "code": str(row["code"]),
                "down_capture": row.get("down_capture"),
                "down_excess": row.get("down_excess"),
                "beta60": row.get("beta"),
                "vol60": row.get("vol"),
                "dd120": row.get("dd120"),
                "amount_yi": row.get("amount_yi"),
                "hard_floor_pass": True,
                "defense_score": row.get("score"),
                "corr_max": row.get("corr_max"),
                "selected": bool(row.get("selected")),
                "selection_status": row.get("status"),
            }
            for row in ranking
        ]

    for day in calendar:
        if day in node_set:
            core = _core_target(conn, day)
            result: dict[str, Any] | None = None
            if risk.get(day, False):
                if state == "normal":
                    trigger = day
                    state = "defense"
                    target, result = basket_fn(conn, day)
                    reason = f"defense_trigger={day}"
                    events.append(
                        {
                            "event_date": day,
                            "event_type": "defense_trigger",
                            "from_state": "normal",
                            "to_state": "defense",
                            "node_date": day,
                            "reason": day,
                        }
                    )
                else:
                    target, result = basket_fn(conn, day)
                    reason = f"defense_node={trigger}" if trigger else "defense_node"
            else:
                if state == "defense":
                    state = "normal"
                    trigger = None
                    reason = "defense_recover"
                    events.append(
                        {
                            "event_date": day,
                            "event_type": "defense_recover",
                            "from_state": "defense",
                            "to_state": "normal",
                            "node_date": day,
                            "reason": "node_normal",
                        }
                    )
                else:
                    reason = "5日节点"
                target = core
            states.append(
                {
                    "strategy_id": "defense",
                    "date": day,
                    "state": state,
                    "reason": reason,
                    "node_date": day,
                }
            )
            holdings[day] = _holding_rows(target, entry_dates, day)
            record_target(day, target, reason, result)
            if state == "defense":
                record_ranking(day, result)
        else:
            if state == "normal" and risk.get(day, False):
                trigger = day
                state = "defense"
                target, result = basket_fn(conn, day)
                reason = f"defense_trigger={day}"
                next_node = next((node for node in nodes if node > day), None)
                events.append(
                    {
                        "event_date": day,
                        "event_type": "defense_trigger",
                        "from_state": "normal",
                        "to_state": "defense",
                        "node_date": next_node,
                        "reason": day,
                    }
                )
                record_target(day, target, reason, result)
                record_ranking(day, result)

    return {
        "start": nodes[0],
        "end": end,
        "nodes": nodes,
        "calendar": calendar,
        "all_calendar": all_calendar,
        "risk": risk,
        "decisions": decisions,
        "events": events,
        "states": states,
        "holdings": holdings,
        "trades": trades,
        "rankings": rankings,
        "factors": factors,
        "basket_results": basket_results,
        "records_by_day": {row["date"]: row for row in decisions},
    }


def _empty(end: str) -> dict[str, Any]:
    return {
        "start": None,
        "end": end,
        "nodes": [],
        "calendar": [],
        "all_calendar": [],
        "risk": {},
        "decisions": [],
        "events": [],
        "states": [],
        "holdings": {},
        "trades": {},
        "rankings": {},
        "factors": {},
        "basket_results": {},
        "records_by_day": {},
    }


def equity_codes(target: dict[str, Any]) -> set[str]:
    """篮子里的权益部分（去掉国债）；防御持仓与排除回退共用同一口径。"""
    return {
        str(code)
        for code, weight in target.items()
        if code != TREASURY and float(weight or 0) > EPS
    }


def candidate_codes(result: dict[str, Any] | None) -> set[str]:
    """防御当日候选池：参与防御打分的全部标的（过硬底线，不含国债）。"""
    if not result:
        return set()
    return {
        str(row.get("code"))
        for row in (result.get("ranking") or [])
        if row.get("code") and str(row.get("code")) != TREASURY
    }


def exclusion_codes(record: dict[str, Any] | None) -> set[str]:
    """防御活跃日 core 的排除集：当日防御候选池；缺失时退回防御权益篮子。"""
    if not record or record.get("state") != "defense":
        return set()
    codes = {str(code) for code in (record.get("candidates") or [])}
    return codes or equity_codes(record.get("target") or {})


def basket_at(
    conn: sqlite3.Connection,
    day: str,
    basket_fn: BasketFn | None = None,
) -> tuple[dict[str, float], dict[str, Any] | None]:
    """单节点排除用：风险日才计算篮子；风险解除返回空。"""
    row = conn.execute(
        "SELECT risk_condition FROM fact_macro_daily WHERE signal_date=?",
        (day,),
    ).fetchone()
    if not row or not row["risk_condition"]:
        return {}, None
    return (basket_fn or default_basket)(conn, day)
