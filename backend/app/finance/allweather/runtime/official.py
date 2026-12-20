"""最近一条全天候正式记录的只读视图，供今日数据卡片使用。"""

from __future__ import annotations

import sqlite3
from typing import Any

from app.finance.allweather.reasons import reason_text, warnings_from_note


def _market_returns(conn: sqlite3.Connection, day: str) -> dict[str, float]:
    previous = conn.execute("SELECT MAX(date) FROM etf_daily WHERE date < ?", (day,)).fetchone()
    if previous is None or previous[0] is None:
        return {}
    prev_day = str(previous[0])[:10]
    rows = conn.execute(
        "SELECT date, code, close FROM etf_daily WHERE date IN (?, ?) AND close > 0",
        (day, prev_day),
    ).fetchall()
    prices: dict[str, dict[str, float]] = {day: {}, prev_day: {}}
    for item in rows:
        prices[str(item["date"])].setdefault(str(item["code"]), float(item["close"]))
    return {
        code: round(close / prices[prev_day][code] - 1.0, 8)
        for code, close in prices[day].items()
        if prices[prev_day].get(code)
    }


def _latest_state(conn: sqlite3.Connection, day: str | None) -> sqlite3.Row | None:
    if day:
        return conn.execute(
            "SELECT * FROM allweather_state_daily WHERE date <= ? ORDER BY date DESC LIMIT 1",
            (day,),
        ).fetchone()
    return conn.execute(
        "SELECT * FROM allweather_state_daily ORDER BY date DESC LIMIT 1"
    ).fetchone()


def _latest_rebalance_state(
    conn: sqlite3.Connection, day: str | None
) -> sqlite3.Row | None:
    if day:
        return conn.execute(
            "SELECT * FROM allweather_state_daily WHERE is_rebalance=1 AND date <= ? "
            "ORDER BY date DESC LIMIT 1",
            (day,),
        ).fetchone()
    return conn.execute(
        "SELECT * FROM allweather_state_daily WHERE is_rebalance=1 "
        "ORDER BY date DESC LIMIT 1"
    ).fetchone()


def _official_payload(conn: sqlite3.Connection, state: sqlite3.Row) -> dict[str, Any]:
    """把一个 allweather_state_daily 行展开成今日页/记录页使用的正式记录。"""
    date = str(state["date"])[:10]
    held_returns = {
        str(item["code"]): item["day_return"]
        for item in conn.execute(
            "SELECT code, day_return FROM allweather_pnl_daily WHERE date=?", (date,)
        )
        if item["day_return"] is not None
    }
    market_returns = _market_returns(conn, date)

    def day_return(code: str) -> float | None:
        return held_returns.get(code, market_returns.get(code))

    pnl = [
        {
            "code": item["code"],
            "name": item["name"],
            "sleeve": item["sleeve"],
            "weight_start": item["weight_start"],
            "close_start": item["close_start"],
            "close_end": item["close_end"],
            "day_return": item["day_return"],
            "contribution": item["contribution"],
            "stale": bool(item["stale"]),
        }
        for item in conn.execute(
            "SELECT code, name, sleeve, weight_start, close_start, close_end, "
            " day_return, contribution, stale FROM allweather_pnl_daily "
            "WHERE date=? ORDER BY weight_start DESC, code",
            (date,),
        )
    ]
    positions = [
        {
            "code": item["code"],
            "name": item["name"],
            "sleeve": item["sleeve"],
            "weight": item["weight"],
            "close": item["close"],
            "price_date": item["price_date"],
            "stale": bool(item["stale"]),
            "entry_date": item["entry_date"],
            "day_return": day_return(str(item["code"])),
        }
        for item in conn.execute(
            "SELECT code, name, sleeve, weight, close, price_date, stale, entry_date "
            "FROM allweather_position_daily WHERE date=? ORDER BY weight DESC, code",
            (date,),
        )
    ]
    trades = [
        {
            "seq": item["seq"],
            "code": item["code"],
            "name": item["name"],
            "action": item["action"],
            "prev_weight": item["prev_weight"],
            "target_weight": item["target_weight"],
            "delta_weight": item["delta_weight"],
            "price": item["price"],
            "price_date": item["price_date"],
            "stale": bool(item["stale"]),
            "reason": item["reason"],
            "reason_text": reason_text(str(item["reason"])),
            "day_return": day_return(str(item["code"])),
        }
        for item in conn.execute(
            "SELECT seq, code, name, action, prev_weight, target_weight, delta_weight, "
            " price, price_date, stale, reason FROM allweather_trade_ledger "
            "WHERE date=? ORDER BY seq",
            (date,),
        )
    ]
    extra_codes = []
    if any(row["stale"] for row in pnl) or any(row["stale"] for row in positions):
        extra_codes.append("prices_stale")
    if any(row["stale"] for row in trades):
        extra_codes.append("target_price_missing")
    reasons = str(state["reason"])
    return {
        "date": date,
        "state_before": state["state_before"],
        "state": state["state"],
        "regime": state["regime"],
        "reason": reasons,
        "reason_text": reason_text(reasons),
        "is_due": bool(state["is_due"]),
        "is_rebalance": bool(state["is_rebalance"]),
        "last_rebalance_date": state["last_rebalance_date"],
        "days_since_rebalance": state["days_since_rebalance"],
        "nav_start": state["nav_start"],
        "nav": state["nav"],
        "day_return": state["day_return"],
        "contribution_sum": state["contribution_sum"],
        "cash_weight_start": state["cash_weight_start"],
        "cash_weight": state["cash_weight"],
        "overlay_exposure_start": (
            state["overlay_exposure_start"] if "overlay_exposure_start" in state.keys() else None
        ),
        "overlay_exposure": (
            state["overlay_exposure"] if "overlay_exposure" in state.keys() else None
        ),
        "overlay_vol20": state["overlay_vol20"] if "overlay_vol20" in state.keys() else None,
        "theme_risk_multiplier": (
            state["theme_risk_multiplier"]
            if "theme_risk_multiplier" in state.keys()
            else None
        ),
        "split_consensus_active": (
            bool(state["split_consensus_active"])
            if "split_consensus_active" in state.keys()
            and state["split_consensus_active"] is not None
            else False
        ),
        "split_consensus_industries": (
            [
                item
                for item in str(state["split_consensus_industries"] or "").split(",")
                if item
            ]
            if "split_consensus_industries" in state.keys()
            else []
        ),
        "split_consensus_market_factor": (
            state["split_consensus_market_factor"]
            if "split_consensus_market_factor" in state.keys()
            else None
        ),
        "split_consensus_industry_factor": (
            state["split_consensus_industry_factor"]
            if "split_consensus_industry_factor" in state.keys()
            else None
        ),
        "positions_count": state["positions_count"],
        "turnover": state["turnover"],
        "data_status": state["data_status"],
        "data_note": state["data_note"],
        "created_at": state["created_at"],
        "warnings": warnings_from_note(state["data_note"], tuple(extra_codes)),
        "pnl": pnl,
        "positions": positions,
        "trades": trades,
    }


def latest_official(conn: sqlite3.Connection, day: str | None = None) -> dict[str, Any] | None:
    """只读返回截至 day（含）的最新一条正式记录（含持仓/收益/交易明细）。"""
    state = _latest_state(conn, day)
    if state is None:
        return None
    return _official_payload(conn, state)


def latest_rebalance(conn: sqlite3.Connection, day: str | None = None) -> dict[str, Any] | None:
    """只读返回截至 day（含）最近一次实际换仓日（is_rebalance=1）的正式记录。"""
    state = _latest_rebalance_state(conn, day)
    if state is None:
        return None
    return _official_payload(conn, state)
