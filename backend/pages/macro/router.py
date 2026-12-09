"""宏观总览：只读关键因子，不输出持仓/交易决策。

- 沪深300 OHLC + MA250 + breadth60 历史：来自 fact_macro_daily / index_daily；
- 当前 MA60 水位清单：复用 fact_macro_daily 同一权益 ETF 口径，计算每只 ETF 的
  close/MA60、偏离、1/5/20 日收益和主题；只作为热力图与观察清单。
"""

from __future__ import annotations

import threading
import time
from typing import Any

from fastapi import APIRouter, HTTPException

from domains.facts import store as analytics_repo
from domains.macro import intraday as macro_intraday
from domains.macro import snapshot as macro_snapshot
from domains.shared.config import DB_PATH
from domains.shared.db import get_conn

router = APIRouter(prefix="/api/macro", tags=["macro"])

_CACHE_LOCK = threading.Lock()
_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_TTL_SEC = 60.0

def _latest_macro(conn: Any) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM fact_macro_daily ORDER BY signal_date DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def _history(conn: Any) -> list[dict[str, Any]]:
    macro_rows = conn.execute(
        "SELECT signal_date, hs300_close, hs300_ma250, breadth60, breadth_threshold, risk_condition, "
        "ret1_valid, ret1_up, ret1_down, ret1_flat, ret1_up_ratio, ret1_down_ratio, ret1_flat_ratio, "
        "median_ret1 "
        "FROM fact_macro_daily ORDER BY signal_date"
    ).fetchall()
    ohlc = {
        str(row["date"])[:10]: dict(row)
        for row in conn.execute(
            "SELECT date, open, high, low, close FROM index_daily WHERE code='000300' ORDER BY date"
        )
    }
    out: list[dict[str, Any]] = []
    for row in macro_rows:
        day = str(row["signal_date"])[:10]
        bar = ohlc.get(day)
        if not bar or bar.get("close") is None:
            continue
        out.append(
            {
                "date": day,
                "open": bar.get("open"),
                "high": bar.get("high"),
                "low": bar.get("low"),
                "close": bar["close"],
                "ma250": row["hs300_ma250"],
                "breadth60": row["breadth60"],
                "threshold": row["breadth_threshold"],
                "risk": bool(row["risk_condition"]),
                "ret1_valid": row["ret1_valid"],
                "ret1_up": row["ret1_up"],
                "ret1_down": row["ret1_down"],
                "ret1_flat": row["ret1_flat"],
                "ret1_up_ratio": row["ret1_up_ratio"],
                "ret1_down_ratio": row["ret1_down_ratio"],
                "ret1_flat_ratio": row["ret1_flat_ratio"],
                "median_ret1": row["median_ret1"],
            }
        )
    return out




def _provisional_row(history: list[dict[str, Any]], live: dict[str, Any]) -> dict[str, Any] | None:
    """把今日盘中估算合成为历史序列的最后一行（仅用于图表，不写事实表）。"""
    if live.get("is_previous"):
        return None
    trade_date = live.get("trade_date")
    points = live.get("points") or []
    hs = live.get("hs300") or {}
    current = hs.get("price")
    if not trade_date or not points or current is None:
        return None
    prices = [float(point["hs300_price"]) for point in points if point.get("hs300_price") is not None]
    if not prices:
        prices = [float(current)]
    prior = [row for row in history if str(row.get("date")) < str(trade_date)]
    closes = [float(row["close"]) for row in prior if row.get("close") is not None]
    ma250 = (
        round((sum(closes[-249:]) + float(current)) / 250, 4)
        if len(closes) >= 249
        else (prior[-1].get("ma250") if prior else None)
    )
    breadth = live.get("breadth60")
    threshold = float(live.get("threshold") or 0.3)
    risk = bool(
        breadth is not None
        and ma250 is not None
        and float(breadth) < threshold
        and float(current) < float(ma250)
    )
    valid = int(live.get("valid") or 0)
    up = int(live.get("up") or 0)
    down = int(live.get("down") or 0)
    flat = int(live.get("flat") or 0)
    return {
        "date": str(trade_date),
        "open": round(prices[0], 4),
        "high": round(max(prices), 4),
        "low": round(min(prices), 4),
        "close": round(float(current), 4),
        "ma250": ma250,
        "breadth60": breadth,
        "threshold": threshold,
        "risk": risk,
        "ret1_valid": valid,
        "ret1_up": up,
        "ret1_down": down,
        "ret1_flat": flat,
        "ret1_up_ratio": round(up / valid, 6) if valid else None,
        "ret1_down_ratio": round(down / valid, 6) if valid else None,
        "ret1_flat_ratio": round(flat / valid, 6) if valid else None,
        "median_ret1": live.get("median_pct"),
        "intraday": True,
    }


def _snapshot(conn: Any, macro: dict[str, Any]) -> dict[str, Any]:
    as_of = str(macro["signal_date"])[:10]
    snapshot = macro_snapshot.load_snapshot(conn, as_of, macro)
    if snapshot is not None:
        return snapshot
    # 旧库/首次部署还没物化：现场重算一次并写入，之后请求直接读表。
    snapshot = macro_snapshot.build_snapshot(conn, as_of, macro)
    rows = snapshot.get("etfs") or []
    if rows:
        analytics_repo.replace_macro_breadth(conn, as_of, rows)
    return snapshot


@router.get("/live")
def live() -> dict[str, Any]:
    """今日实时广度：盘中每 15 秒采样；返回当前值、今日序列和图表用的临时日线。"""
    conn = get_conn()
    snapshot = macro_intraday.snapshot(conn)
    snapshot["provisional"] = _provisional_row(_history(conn), snapshot)
    return snapshot


@router.get("/live/summary")
def live_summary() -> dict[str, Any]:
    """轻量盘中汇总：只返回当前值，不返回 points；今日页市场温度 15 秒轮询用。"""
    snapshot = macro_intraday.snapshot(get_conn())
    return {key: value for key, value in snapshot.items() if key != "points"}


@router.get("/overview")
def overview() -> dict[str, Any]:
    """宏观总览：K线/MA250、breadth60、MA60 上方清单；不包含任何持仓或交易决策。"""
    conn = get_conn()
    macro = _latest_macro(conn)
    if macro is None:
        raise HTTPException(status_code=404, detail="尚无宏观快照，请先运行分析层回填")
    as_of = str(macro["signal_date"])[:10]
    key = f"{DB_PATH}:{as_of}"
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
        if hit is not None and time.time() - hit[0] < _CACHE_TTL_SEC:
            return hit[1]
    data = {
        "as_of": as_of,
        "macro": macro,
        "history": _history(conn),
        "breadth": _snapshot(conn, macro),
    }
    with _CACHE_LOCK:
        _CACHE[key] = (time.time(), data)
    return data
