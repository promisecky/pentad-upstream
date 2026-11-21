"""三策略统一 API：只读 L3 实体，不再让页面各自算策略。"""
from __future__ import annotations

import sqlite3
from typing import Any, Optional

from fastapi import APIRouter, HTTPException

from data.store import analytics_repo
from data.store.database import get_conn
from domain.contracts import STRATEGIES
from domain.entities import StrategyId
from services import strategy_store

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
        out.append(
            {
                **row,
                "down_capture": m.get("down_capture"),
                "down_excess": m.get("down_excess"),
                "beta": m.get("beta60"),
                "vol": m.get("vol60"),
                "dd120": m.get("dd120"),
                "amount_yi": m.get("amount_yi"),
                "score": m.get("defense_score"),
            }
        )
    return out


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


@router.get("/{strategy_id}/today")
def today(strategy_id: str) -> dict[str, Any]:
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    state = strategy_store.latest_state(conn, sid.value, "9999-12-31")
    if state is None:
        raise HTTPException(status_code=404, detail=f"{sid.value} 尚无策略状态")
    holdings = strategy_store.holdings(conn, sid.value, state["date"])
    nav = strategy_store.nav(conn, sid.value)
    return {
        "strategy_id": sid.value,
        "state": state,
        "holdings": _enrich_defense(conn, state["date"], _enrich(conn, holdings))
        if sid == StrategyId.DEFENSE
        else _enrich(conn, holdings),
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
    ascending = sorted(dates)
    out = []
    for day in dates:
        state = strategy_store.latest_state(conn, sid.value, day)
        rows = strategy_store.holdings(conn, sid.value, day)
        nxt = ascending[ascending.index(day) + 1] if ascending.index(day) + 1 < len(ascending) else None
        node_return = 0.0 if state and state["state"] == "cash" else None
        if rows and nxt:
            num = den = 0.0
            for h in rows:
                if h.get("weight") is None:
                    continue
                got = conn.execute(
                    "SELECT close FROM etf_daily WHERE code=? AND date IN (?, ?) ORDER BY date",
                    (h["code"], day, nxt),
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
                "holdings": _enrich_defense(conn, day, _enrich(conn, rows))
                if sid == StrategyId.DEFENSE
                else _enrich(conn, rows),
            }
        )
    return {"strategy_id": sid.value, "nodes": out}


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
