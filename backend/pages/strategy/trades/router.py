"""策略 / 交易记录：周月台账、单策略日账本、节点与事件。"""

from __future__ import annotations

import sqlite3
from typing import Any, Optional

from fastapi import APIRouter, HTTPException

from domains.entities import StrategyId
from domains.shared import cache as read_model
from domains.shared import clock as data_clock
from domains.shared.db import get_conn
from domains.strategy import store as strategy_store
from pages.strategy.common import (
    _attach_defense_period,
    _enrich,
    _enrich_defense,
    _index_return,
    _nav_value,
    _segment_return,
    _strategy_today,
    _today,
    _top10_return,
    _validate,
    _weighted_return,
)
from pipelines.build import ledger as strategy_ledger

router = APIRouter(prefix="/api/strategies", tags=["strategies"])



def _paginate_periods(data: dict[str, Any], page: int | None, page_size: int | None) -> dict[str, Any]:
    """按展示顺序分页：第 1 页是最新一页；后端仍按时间升序返回，前端反转展示。"""
    periods = data["periods"]
    total = len(periods)
    if not page_size:
        return {**data, "total": total}
    size = min(200, max(1, page_size))
    current = max(1, page or 1)
    end = total - (current - 1) * size
    start = max(0, end - size)
    return {**data, "periods": periods[start:end] if end > 0 else [], "total": total}

@router.get("/ledger")
def ledger_summary(
    group: str = "week",
    start: Optional[str] = None,  # noqa: UP045
    end: Optional[str] = None,  # noqa: UP045
    page: Optional[int] = None,  # noqa: UP045
    page_size: Optional[int] = None,  # noqa: UP045
) -> dict[str, Any]:
    """周/月汇总：从日度账本聚合，三策略按同一周/月键对齐；可按最新优先分页。"""
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    try:
        data = strategy_ledger.summary(conn, group=group, start=start, end=end)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return _paginate_periods(data, page, page_size)

@router.get("/{strategy_id}/ledger")
def ledger(
    strategy_id: str,
    start: Optional[str] = None,  # noqa: UP045
    end: Optional[str] = None,  # noqa: UP045
) -> dict[str, Any]:
    """单策略日度账本 + 决策段；段只是日度行的展示聚合。"""
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    read_model.ensure_schema(conn)
    start = start or None
    end = end or None
    return read_model.get_or_build(
        conn,
        read_model.ledger_key(sid.value, start, end),
        read_model.revision(conn),
        lambda: _ledger_payload(conn, sid, start, end),
        f"{read_model.LEDGER_KEY_PREFIX}:{sid.value}:",
    )

def _ledger_payload(
    conn: sqlite3.Connection,
    sid: StrategyId,
    start: str | None,
    end: str | None,
) -> dict[str, Any]:
    days = strategy_ledger.daily(conn, sid.value, start, end)
    segments = strategy_ledger.segments(conn, sid.value, start, end)
    return {
        "strategy_id": sid.value,
        "as_of": days[-1]["date"] if days else None,
        "days": [
            {
                **day,
                "positions": _enrich(conn, day["positions"]),
                "positions_start": _enrich(conn, day.get("positions_start", [])),
                "trades": _enrich(conn, day["trades"]),
            }
            for day in days
        ],
        "segments": [
            {**segment, "holdings": _enrich(conn, segment["holdings"]), "trades": _enrich(conn, segment["trades"])}
            for segment in segments
        ],
    }

@router.get("/{strategy_id}/segments")
def ledger_segments(
    strategy_id: str,
    start: Optional[str] = None,  # noqa: UP045
    end: Optional[str] = None,  # noqa: UP045
) -> dict[str, Any]:
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    return {"strategy_id": sid.value, "segments": strategy_ledger.segments(conn, sid.value, start, end)}

@router.get("/{strategy_id}/today")
def today(strategy_id: str) -> dict[str, Any]:
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    clock = data_clock.resolve(conn, today=_today())
    show_day = bool(clock.preopen or (clock.as_of and clock.today == clock.as_of))
    return _strategy_today(conn, sid, clock.as_of, today=clock.today, show_day=show_day)

@router.get("/{strategy_id}/state")
def state(strategy_id: str, date: Optional[str] = None) -> dict[str, Any]:  # noqa: UP045
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    day = date or conn.execute("SELECT MAX(date) FROM strategy_state WHERE strategy_id=?", (sid.value,)).fetchone()[0]
    if not day:
        raise HTTPException(status_code=404, detail="尚无策略状态")
    row = strategy_store.latest_state(conn, sid.value, day)
    if row is None:
        raise HTTPException(status_code=404, detail=f"{sid.value} 在 {day} 前没有状态")
    return row

@router.get("/{strategy_id}/holdings")
def holdings(strategy_id: str, date: Optional[str] = None) -> dict[str, Any]:  # noqa: UP045
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    daily_state = strategy_store.latest_state_daily(conn, sid.value, "9999-12-31")
    day = date or (daily_state or {}).get("date") or strategy_store.latest_position_date(conn, sid.value)
    if day and daily_state:
        rows = strategy_store.positions_on(conn, sid.value, day)
        source = "ledger"
    else:
        day = day or strategy_store.last_holding_date(conn, sid.value)
        rows = strategy_store.holdings(conn, sid.value, day) if day else []
        source = "node"
    if not day:
        raise HTTPException(status_code=404, detail="尚无策略持仓")
    enriched = _enrich_defense(conn, day, _enrich(conn, rows)) if sid == StrategyId.DEFENSE else _enrich(conn, rows)
    return {"strategy_id": sid.value, "date": day, "signal_date": day, "source": source, "holdings": enriched}

def _trade_counts(conn: sqlite3.Connection, strategy_id: str, day: str) -> dict[str, int]:
    counts = {"hold": 0, "buy": 0, "sell": 0}
    for row in conn.execute(
        "SELECT action, COUNT(*) AS n FROM strategy_trade WHERE strategy_id=? AND signal_date=? GROUP BY action",
        (strategy_id, day),
    ):
        if row["action"] in counts:
            counts[row["action"]] = int(row["n"])
    return counts

@router.get("/{strategy_id}/nodes")
def nodes(
    strategy_id: str,
    start: Optional[str] = None,  # noqa: UP045
    end: Optional[str] = None,  # noqa: UP045
) -> dict[str, Any]:
    """策略节点列表：以 strategy_state 为骨架，现金节点也必须返回。"""
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    read_model.ensure_schema(conn)
    start = start or None
    end = end or None
    return read_model.get_or_build(
        conn,
        read_model.nodes_key(sid.value, start, end),
        read_model.revision(conn),
        lambda: _nodes_payload(conn, sid, start, end),
        f"{read_model.NODES_KEY_PREFIX}:{sid.value}:",
    )

def _nodes_payload(
    conn: sqlite3.Connection,
    sid: StrategyId,
    start: str | None,
    end: str | None,
) -> dict[str, Any]:
    sql = "SELECT DISTINCT date FROM strategy_state WHERE strategy_id=?"
    params: list[Any] = [sid.value]
    if start:
        sql += " AND date>=?"
        params.append(start)
    if end:
        sql += " AND date<=?"
        params.append(end)
    sql += " ORDER BY date"
    dates = [r["date"] for r in conn.execute(sql, params)]
    defense_events = strategy_store.events(conn, StrategyId.DEFENSE.value) if sid == StrategyId.DEFENSE else []
    as_of = conn.execute("SELECT MAX(date) FROM etf_daily").fetchone()[0]
    out = []
    for index, day in enumerate(dates):
        state = strategy_store.latest_state(conn, sid.value, day)
        rows = strategy_store.holdings(conn, sid.value, day)
        nxt = dates[index + 1] if index + 1 < len(dates) else None
        ongoing = nxt is None
        # 最新一段还没在 strategy_state 里出现下一节点: 收益算到最新行情日，页面上标“持有中”。
        segment_end = nxt or as_of
        if sid == StrategyId.DEFENSE and nxt:
            trig = next(
                (e for e in defense_events if e["event_type"] == "defense_trigger" and day < e["event_date"] < nxt),
                None,
            )
            if trig:
                segment_end = trig["event_date"]
                ongoing = False
        enriched = _enrich_defense(conn, day, _enrich(conn, rows)) if sid == StrategyId.DEFENSE else _enrich(conn, rows)
        if sid == StrategyId.DEFENSE and enriched:
            enriched = _attach_defense_period(conn, enriched, day, segment_end, ongoing)
        if state and state["state"] == "cash":
            node_return: float | None = 0.0
        elif enriched and segment_end:
            node_return = _segment_return(conn, enriched, day, segment_end)
        else:
            node_return = None
        out.append(
            {
                "signal_date": day,
                "state": state,
                "next_node": nxt,
                "ongoing": ongoing,
                "return": node_return,
                "return_end": segment_end if not ongoing and segment_end != nxt else None,
                "nav_start": _nav_value(conn, sid.value, day),
                "nav_end": _nav_value(conn, sid.value, segment_end),
                "top10_return": _top10_return(conn, day, day, segment_end) if segment_end else None,
                "hs300_return": _index_return(conn, day, segment_end) if segment_end else None,
                "holdings": enriched,
                "counts": _trade_counts(conn, sid.value, day),
            }
        )
    return {"strategy_id": sid.value, "nodes": list(reversed(out))}

@router.get("/{strategy_id}/events")
def events(
    strategy_id: str,
    start: Optional[str] = None,  # noqa: UP045
    end: Optional[str] = None,  # noqa: UP045
) -> dict[str, Any]:
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    rows = strategy_store.events(conn, sid.value, start, end)
    for event in rows:
        if event["event_type"] == "defense_trigger" and event.get("node_date"):
            holdings = strategy_store.holdings(conn, StrategyId.DEFENSE.value, event["node_date"])
            event["return"] = _weighted_return(conn, holdings, event["event_date"], event["node_date"])
            event["return_end"] = event["node_date"]
            event["nav_start"] = _nav_value(conn, sid.value, event["event_date"])
            event["nav_end"] = _nav_value(conn, sid.value, event["node_date"])
            macro = conn.execute(
                "SELECT breadth60, breadth_threshold, hs300_below_ma250, risk_condition "
                "FROM fact_macro_daily WHERE signal_date=?",
                (event["event_date"],),
            ).fetchone()
            if macro:
                event["breadth60"] = macro["breadth60"]
                event["breadth_threshold"] = macro["breadth_threshold"]
                event["hs300_below_ma250"] = bool(macro["hs300_below_ma250"])
                event["risk_condition"] = bool(macro["risk_condition"])
            pool = conn.execute(
                "SELECT COUNT(*), SUM(CASE WHEN selection_status <> 'MA60 水下' THEN 1 ELSE 0 END) "
                "FROM factor_defense_daily WHERE signal_date=?",
                (event["event_date"],),
            ).fetchone()
            if pool and pool[0]:
                event["candidate_count"] = int(pool[0])
                event["ma60_above"] = int(pool[1] or 0)
            prev_node = conn.execute(
                "SELECT MAX(signal_date) FROM fitted_core_summary WHERE signal_date <= ?",
                (event["event_date"],),
            ).fetchone()[0]
            if prev_node:
                event["top10_return"] = _top10_return(conn, prev_node, event["event_date"], event["node_date"])
            event["hs300_return"] = _index_return(conn, event["event_date"], event["node_date"])
    return {"strategy_id": sid.value, "events": rows}

@router.get("/{strategy_id}/trades")
def trades(
    strategy_id: str,
    start: Optional[str] = None,  # noqa: UP045
    end: Optional[str] = None,  # noqa: UP045
) -> dict[str, Any]:
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    return {"strategy_id": sid.value, "trades": _enrich(conn, strategy_store.trades(conn, sid.value, start, end))}

@router.get("/{strategy_id}/nav")
def nav(
    strategy_id: str,
    start: Optional[str] = None,  # noqa: UP045
    end: Optional[str] = None,  # noqa: UP045
) -> dict[str, Any]:
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    points = strategy_store.nav(conn, sid.value, start, end)
    return {"strategy_id": sid.value, "points": points, "stats": strategy_store.stats(conn, sid.value, start, end)}

@router.get("/{strategy_id}/ranking")
def ranking(
    strategy_id: str,
    date: Optional[str] = None,  # noqa: UP045
    frequency: str = "weekly",
) -> dict[str, Any]:
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    day = (
        date
        or conn.execute(
            "SELECT MAX(as_of_date) FROM strategy_ranking WHERE strategy_id=? AND frequency=?",
            (sid.value, frequency),
        ).fetchone()[0]
    )
    if not day:
        raise HTTPException(status_code=404, detail="尚无排名")
    return {
        "strategy_id": sid.value,
        "as_of_date": day,
        "frequency": frequency,
        "rows": _enrich(conn, strategy_store.list_ranking(conn, sid.value, day, frequency)),
    }
