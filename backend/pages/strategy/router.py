"""三策略统一 API：只读 L3 实体，不再让页面各自算策略。"""
from __future__ import annotations

import sqlite3
from typing import Any, Optional

from fastapi import APIRouter, HTTPException

from data.store import analytics_repo
from data.store.database import get_conn
from domain.contracts import STRATEGIES
from domain.entities import StrategyId
from pages.daily.review import defense as defense_service
from services import strategy_store
from services.scoring.core import store as core_store

router = APIRouter(prefix="/api/strategies", tags=["strategies"])


def _validate(strategy_id: str) -> StrategyId:
    try:
        return StrategyId(strategy_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=f"未知策略 {strategy_id}") from e


def _names(conn: sqlite3.Connection, codes: list[str]) -> dict[str, str]:
    if not codes:
        return {}
    marks = ",".join("?" * len(codes))
    return {r["code"]: r["name"] for r in conn.execute(f"SELECT code, name FROM etfs WHERE code IN ({marks})", codes)}


def _enrich(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    names = _names(conn, sorted({r["code"] for r in rows}))
    return [{**r, "name": names.get(r["code"])} for r in rows]


def _enrich_defense(conn: sqlite3.Connection, signal_date: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """防御持仓补齐 factor_defense_daily 的原始指标，页面不需要再读静态 JSON。"""
    metrics = {r["code"]: r for r in analytics_repo.list_defense(conn, signal_date)}
    out = []
    for row in rows:
        m = metrics.get(row["code"], {})
        extra = (
            {
                "down_capture": m.get("down_capture"),
                "down_excess": m.get("down_excess"),
                "beta": m.get("beta60"),
                "vol": m.get("vol60"),
                "dd120": m.get("dd120"),
                "amount_yi": m.get("amount_yi"),
                "score": m.get("defense_score"),
            }
            if m
            else {}
        )
        out.append({**row, **extra})
    return out


def _weighted_return(conn: sqlite3.Connection, rows: list[dict[str, Any]], start: str, end: str) -> float | None:
    num = den = 0.0
    for row in rows:
        got = conn.execute(
            "SELECT close FROM etf_daily WHERE code=? AND date IN (?, ?) ORDER BY date",
            (row["code"], start, end),
        ).fetchall()
        if len(got) == 2 and got[0][0] and got[1][0] and row.get("weight") is not None:
            num += float(row["weight"]) * (got[1][0] / got[0][0] - 1)
            den += float(row["weight"])
    return round(num / den, 6) if den else None


def _index_return(conn: sqlite3.Connection, start: str, end: str) -> float | None:
    got = conn.execute(
        "SELECT close FROM index_daily WHERE code='000300' AND date IN (?, ?) ORDER BY date",
        (start, end),
    ).fetchall()
    if len(got) == 2 and got[0][0] and got[1][0]:
        return round(float(got[1][0]) / float(got[0][0]) - 1, 6)
    return None


def _top10_return(conn: sqlite3.Connection, node_date: str, start: str, end: str) -> float | None:
    codes = [r["code"] for r in conn.execute(
        "SELECT code FROM fitted_core_pick WHERE signal_date=? AND core_rank<=10 ORDER BY core_rank",
        (node_date,),
    )]
    if not codes:
        return None
    rows = [{"code": c, "weight": 1 / len(codes)} for c in codes]
    return _weighted_return(conn, rows, start, end)


@router.get("/definitions")
def definitions() -> dict[str, Any]:
    return {
        "strategies": [
            {
                "strategy_id": s.strategy_id.value,
                "label": s.label,
                "rebalance_days": s.rebalance_days,
                "top_n": s.top_n,
                "buffer_rank": s.buffer_rank,
                "evaluation_start": s.evaluation_start,
            }
            for s in STRATEGIES.values()
        ]
    }


@router.get("/macro/latest")
def macro_latest() -> dict[str, Any]:
    conn = get_conn()
    analytics_repo.ensure_schema(conn)
    row = conn.execute("SELECT * FROM fact_macro_daily ORDER BY signal_date DESC LIMIT 1").fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="尚无宏观快照，请先运行分析层回填")
    return dict(row)


def _with_returns(conn: sqlite3.Connection, as_of: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    prev = conn.execute("SELECT MAX(date) FROM etf_daily WHERE date < ?", (as_of,)).fetchone()[0]
    out = []
    for row in rows:
        code = row["code"]
        last = conn.execute("SELECT close FROM etf_daily WHERE code=? AND date=?", (code, as_of)).fetchone()
        prev_row = (
            conn.execute("SELECT close FROM etf_daily WHERE code=? AND date=?", (code, prev)).fetchone()
            if prev
            else None
        )
        entry_date = row.get("entry_date") or row.get("effective_date") or row.get("signal_date")
        entry = conn.execute("SELECT close FROM etf_daily WHERE code=? AND date=?", (code, entry_date)).fetchone()
        last_close = float(last[0]) if last and last[0] else None
        prev_close = float(prev_row[0]) if prev_row and prev_row[0] else None
        entry_close = float(entry[0]) if entry and entry[0] else None
        out.append(
            {
                **row,
                "last_price": last_close,
                "day_return": (last_close / prev_close - 1) if last_close and prev_close else None,
                "node_return": (last_close / entry_close - 1) if last_close and entry_close else None,
            }
        )
    return out


@router.get("/{strategy_id}/today")
def today(strategy_id: str) -> dict[str, Any]:
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    state = strategy_store.latest_state(conn, sid.value, "9999-12-31")
    if state is None:
        raise HTTPException(status_code=404, detail=f"{sid.value} 尚无策略状态")
    holdings = strategy_store.holdings(conn, sid.value, state["date"])
    as_of = conn.execute("SELECT MAX(date) FROM etf_daily").fetchone()[0]
    if sid in (StrategyId.CORE, StrategyId.GATED):
        # 今日以现有节点真源为准，避免迁移快照滞后于最新节点。
        node_date = core_store.node_at(conn, as_of) or state["date"]
        node = core_store.get_node(conn, node_date) or {}
        core_holdings = node.get("holdings") or []
        if sid == StrategyId.GATED and conn.execute(
            "SELECT hs300_below_ma250 FROM fact_macro_daily WHERE signal_date=? ORDER BY signal_date DESC LIMIT 1",
            (as_of,),
        ).fetchone()[0]:
            core_holdings = []
        holdings = [
            {
                "code": p["code"],
                "name": p.get("name"),
                "weight": round(1 / len(core_holdings), 6) if core_holdings else 0,
                "entry_date": node_date,
                "effective_date": node_date,
                "signal_date": node_date,
            }
            for p in core_holdings
        ]
    if sid == StrategyId.DEFENSE and state["state"] == "defense":
        # 今日防御视图以当前动态防御计算为准，保证与“防御篮子”候选面板同一口径。
        preview = defense_service.build_cached(conn)
        rows = [
            {
                "code": p["code"],
                "name": p.get("name"),
                "weight": p["weight"],
                "entry_date": state["date"],
                "effective_date": as_of,
                "signal_date": state["date"],
                **{k: p.get(k) for k in ("down_capture", "down_excess", "beta", "vol", "dd120", "amount_yi", "score")},
            }
            for p in preview.get("picks", [])
        ]
        rows.append(
            {
                "code": preview["treasury"]["code"],
                "name": preview["treasury"]["name"],
                "weight": preview["treasury"]["weight"],
                "entry_date": state["date"],
                "effective_date": as_of,
                "signal_date": state["date"],
            }
        )
        enriched = rows
    else:
        enriched = _enrich(conn, holdings)
    enriched = _with_returns(conn, as_of, enriched)
    weighted_day = weighted_node = 0.0
    total_weight = 0.0
    for h in enriched:
        if h["day_return"] is not None and h.get("weight") is not None:
            weighted_day += h["weight"] * h["day_return"]
            total_weight += h["weight"]
        if h["node_return"] is not None and h.get("weight") is not None:
            weighted_node += h["weight"] * h["node_return"]
    nav = strategy_store.nav(conn, sid.value)
    return {
        "strategy_id": sid.value,
        "as_of": as_of,
        "state": state,
        "holdings": enriched,
        "day_return": round(weighted_day / total_weight, 6) if total_weight else None,
        "node_return": round(weighted_node / total_weight, 6) if total_weight else None,
        "latest_nav": nav[-1] if nav else None,
    }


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
    day = date or strategy_store.last_holding_date(conn, sid.value)
    if not day:
        raise HTTPException(status_code=404, detail="尚无策略持仓")
    rows = strategy_store.holdings(conn, sid.value, day)
    enriched = _enrich_defense(conn, day, _enrich(conn, rows)) if sid == StrategyId.DEFENSE else _enrich(conn, rows)
    return {"strategy_id": sid.value, "signal_date": day, "holdings": enriched}


@router.get("/{strategy_id}/nodes")
def nodes(
    strategy_id: str,
    start: Optional[str] = None,  # noqa: UP045
    end: Optional[str] = None,  # noqa: UP045
) -> dict[str, Any]:
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    sql = "SELECT DISTINCT signal_date FROM strategy_holding WHERE strategy_id=?"
    params: list[Any] = [sid.value]
    if start:
        sql += " AND signal_date>=?"
        params.append(start)
    if end:
        sql += " AND signal_date<=?"
        params.append(end)
    sql += " ORDER BY signal_date DESC"
    dates = [r["signal_date"] for r in conn.execute(sql, params)]
    all_dates = [
        r["signal_date"]
        for r in conn.execute(
            "SELECT DISTINCT signal_date FROM strategy_holding WHERE strategy_id=? ORDER BY signal_date",
            (sid.value,),
        )
    ]
    ascending = sorted(all_dates)
    latest_day = dates[0] if dates else None
    defense_events = strategy_store.events(conn, StrategyId.DEFENSE.value) if sid == StrategyId.DEFENSE else []
    out = []
    for day in dates:
        state = strategy_store.latest_state(conn, sid.value, day)
        rows = strategy_store.holdings(conn, sid.value, day)
        if day == latest_day:
            # 最新节点用现有节点/防御计算的真源，避免迁移快照滞后。
            node = core_store.get_node(conn, day) or {}
            core_rows = node.get("holdings") or []
            if sid in (StrategyId.CORE, StrategyId.GATED):
                rows = [
                    {
                        "code": p["code"],
                        "name": p.get("name"),
                        "weight": round(1 / len(core_rows), 6) if core_rows else 0,
                        "entry_date": day,
                        "effective_date": day,
                    }
                    for p in ([] if sid == StrategyId.GATED and state and state["state"] == "cash" else core_rows)
                ]
            elif sid == StrategyId.DEFENSE and state and state["state"] == "defense":
                preview = defense_service.build_cached(conn)
                rows = [
                    {
                        "code": p["code"],
                        "name": p.get("name"),
                        "weight": p["weight"],
                        "entry_date": day,
                        "effective_date": day,
                        **{
                            k: p.get(k)
                            for k in ("down_capture", "down_excess", "beta", "vol", "dd120", "amount_yi", "score")
                        },
                    }
                    for p in preview.get("picks", [])
                ] + [
                    {
                        "code": preview["treasury"]["code"],
                        "name": preview["treasury"]["name"],
                        "weight": preview["treasury"]["weight"],
                        "entry_date": day,
                        "effective_date": day,
                    }
                ]
        nxt = ascending[ascending.index(day) + 1] if ascending.index(day) + 1 < len(ascending) else None
        segment_end = nxt
        if sid == StrategyId.DEFENSE and nxt:
            trig = next(
                (e for e in defense_events if e["event_type"] == "defense_trigger" and day < e["event_date"] < nxt),
                None,
            )
            if trig:
                segment_end = trig["event_date"]
        node_return = 0.0 if state and state["state"] == "cash" else None
        if rows and segment_end:
            num = den = 0.0
            for h in rows:
                if h.get("weight") is None:
                    continue
                got = conn.execute(
                    "SELECT close FROM etf_daily WHERE code=? AND date IN (?, ?) ORDER BY date",
                    (h["code"], day, segment_end),
                ).fetchall()
                if len(got) == 2 and got[0][0] and got[1][0]:
                    num += float(h["weight"]) * (got[1][0] / got[0][0] - 1)
                    den += float(h["weight"])
            node_return = round(num / den, 6) if den else None
        out.append(
            {
                "signal_date": day,
                "state": state,
                "return": node_return,
                "return_end": segment_end if segment_end != nxt else None,
                "top10_return": _top10_return(conn, day, day, segment_end) if segment_end else None,
                "hs300_return": _index_return(conn, day, segment_end) if segment_end else None,
                "holdings": _enrich_defense(conn, day, _enrich(conn, rows))
                if sid == StrategyId.DEFENSE
                else _enrich(conn, rows),
            }
        )
    return {"strategy_id": sid.value, "nodes": out}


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
    day = date or conn.execute(
        "SELECT MAX(as_of_date) FROM strategy_ranking WHERE strategy_id=? AND frequency=?",
        (sid.value, frequency),
    ).fetchone()[0]
    if not day:
        raise HTTPException(status_code=404, detail="尚无排名")
    return {
        "strategy_id": sid.value,
        "as_of_date": day,
        "frequency": frequency,
        "rows": _enrich(conn, strategy_store.list_ranking(conn, sid.value, day, frequency)),
    }
