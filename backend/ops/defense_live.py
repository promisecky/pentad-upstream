"""Live defense state machine/read model.

The canonical defense rule:
- risk day = fact_macro_daily.risk_condition (breadth60 < 30% and HS300 < MA250);
- risk confirmed at close; defense starts next trading day;
- defense locks until the next core node;
- at a node: risk still -> re-select the defense basket; risk cleared -> recover to core;
- midweek trigger is allowed; recovery only at a node.

This module replaces the migration defense state/events with a live, point-in-time
decision chain. The defense basket at every trigger/node is computed by
`pages.daily.review.defense.build_at(as_of, with_ma60=True)`, so it only uses
data available at the decision date.

It writes:
- strategy_state / strategy_holding / strategy_trade / strategy_event for defense;
- strategy_ranking for defense (live selection);
- factor_defense_daily at defense decision dates;
- strategy_nav for defense, derived from the same daily positions.

The caller (`ops.strategy_sync.sync_all`) must run this after core/gated holdings
are synced and before `ops.strategy_ledger.rebuild`.
"""

from __future__ import annotations

import sqlite3
from typing import Any, Callable

from data.store import analytics_repo
from domain.ledger import LedgerDecision, build_ledger
from pages.daily.review import defense
from services import strategy_store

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


def _default_basket(conn: sqlite3.Connection, day: str) -> tuple[dict[str, float], dict[str, Any]]:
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


def _trade_rows(
    conn: sqlite3.Connection,
    prev: dict[str, float],
    target: dict[str, float],
    day: str,
    reason: str,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for code in sorted(set(prev) | set(target)):
        before = float(prev.get(code, 0.0))
        after = float(target.get(code, 0.0))
        delta = after - before
        if abs(delta) <= EPS:
            if code in prev and code in target:
                rows.append(
                    {
                        "trade_date": day,
                        "signal_date": day,
                        "code": code,
                        "action": "hold",
                        "weight": round(after, 8),
                        "price": _close(conn, code, day),
                        "reason": reason,
                    }
                )
            continue
        rows.append(
            {
                "trade_date": day,
                "signal_date": day,
                "code": code,
                "action": "buy" if delta > 0 else "sell",
                "weight": round(after, 8) if delta > 0 else None,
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


def _nav_from_ledger(
    conn: sqlite3.Connection,
    result: Any,
    calendar: list[str],
    start: str,
    end: str,
) -> list[dict[str, Any]]:
    dates = [day for day in calendar if start <= day <= end]
    if not dates:
        return []
    rows: list[dict[str, Any]] = []
    nav = 1.0
    peak = 1.0
    rows.append({"date": dates[0], "nav": 1.0, "daily_return": None, "drawdown": 0.0})
    for index in range(1, len(dates)):
        day = dates[index]
        previous = dates[index - 1]
        daily = 0.0
        for position in result.positions_start_by_day.get(day, []):
            weight = float(position.get("weight") or 0)
            if weight <= EPS:
                continue
            close = _close(conn, position["code"], day)
            prev_close = _close(conn, position["code"], previous)
            if close is None or prev_close in (None, 0):
                continue
            daily += weight * (float(close) / float(prev_close) - 1)
        nav *= 1.0 + daily
        peak = max(peak, nav)
        rows.append(
            {
                "date": day,
                "nav": round(nav, 8),
                "daily_return": round(daily, 8),
                "drawdown": round(nav / peak - 1, 8),
            }
        )
    return rows


def _empty(end: str) -> dict[str, Any]:
    return {
        "start": None,
        "end": end,
        "decisions": [],
        "events": [],
        "states": [],
        "holdings": {},
        "trades": {},
        "rankings": {},
        "factors": {},
        "nav": [],
    }


def build(
    conn: sqlite3.Connection,
    start: str | None = None,
    end: str | None = None,
    basket_fn: BasketFn | None = None,
) -> dict[str, Any]:
    """Build live defense decisions; does not write."""
    end = end or str(conn.execute("SELECT MAX(date) FROM etf_daily").fetchone()[0])[:10]
    nodes_all = [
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
    basket_fn = basket_fn or _default_basket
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

    def record_target(day: str, target: dict[str, float], reason: str) -> None:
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
                "node_date": day if day in node_set else next((n for n in nodes if n > day), None),
                "trigger": trigger,
            }
        )
        previous = target

    def record_ranking(day: str, result: dict[str, Any] | None) -> None:
        if not result:
            return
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
        factor_rows = []
        for row in ranking:
            factor_rows.append(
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
            )
        factors[day] = factor_rows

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
            record_target(day, target, reason)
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
                record_target(day, target, reason)
                record_ranking(day, result)

    ledger_decisions = [
        LedgerDecision(
            decision_date=row["date"],
            effective_date=row["effective_date"],
            state=row["state"],
            reason=row["reason"],
            target=tuple(sorted((code, float(weight)) for code, weight in row["target"].items())),
            node_date=row.get("node_date"),
            source="live",
        )
        for row in decisions
        if row.get("effective_date") and row["effective_date"] > row["date"]
    ]
    result = build_ledger(calendar, ledger_decisions, end_date=end)
    nav = _nav_from_ledger(conn, result, calendar, nodes[0], end)
    return {
        "start": nodes[0],
        "end": end,
        "decisions": decisions,
        "events": events,
        "states": states,
        "holdings": holdings,
        "trades": trades,
        "rankings": rankings,
        "factors": factors,
        "nav": nav,
        "ledger_positions": result.positions_by_day,
    }


def rebuild(
    conn: sqlite3.Connection,
    start: str | None = None,
    end: str | None = None,
    basket_fn: BasketFn | None = None,
) -> dict[str, Any]:
    """Replace defense L3 tables with the live decision chain."""
    data = build(conn, start=start, end=end, basket_fn=basket_fn)
    if not data["start"]:
        return {
            "start": None,
            "events": 0,
            "states": 0,
            "holdings": 0,
            "trades": 0,
            "rankings": 0,
            "factors": 0,
            "nav": 0,
        }
    strategy_store.delete_strategy_nodes(conn, "defense")
    strategy_store.replace_state(conn, data["states"])
    for day, rows in data["holdings"].items():
        strategy_store.replace_holdings(conn, "defense", day, rows)
    for day, rows in data["trades"].items():
        strategy_store.replace_trades(conn, "defense", day, rows)
    strategy_store.replace_events(conn, "defense", data["events"])
    for day, rows in data["rankings"].items():
        strategy_store.replace_ranking(conn, "defense", day, "weekly", rows)
    with conn:
        conn.execute(
            "DELETE FROM factor_defense_daily WHERE signal_date>=? AND signal_date<=?",
            (data["start"], data["end"]),
        )
    for day, rows in data["factors"].items():
        analytics_repo.replace_defense(conn, day, rows)
    strategy_store.replace_nav(conn, "defense", data["nav"])
    return {
        "start": data["start"],
        "end": data["end"],
        "events": len(data["events"]),
        "states": len(data["states"]),
        "holdings": sum(len(rows) for rows in data["holdings"].values()),
        "trades": sum(len(rows) for rows in data["trades"].values()),
        "rankings": sum(len(rows) for rows in data["rankings"].values()),
        "factors": sum(len(rows) for rows in data["factors"].values()),
        "nav": len(data["nav"]),
    }
