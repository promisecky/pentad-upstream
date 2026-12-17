"""盘中宏观实时接口：/api/macro/live。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from app.core.db import get_conn
from app.finance.api import get_macro_api
from app.finance.today.sampling import intraday as macro_intraday

router = APIRouter(prefix="/api/macro", tags=["macro-live"])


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
        "regime": get_macro_api().regime(
            None if ma250 is None or current is None else int(float(current) < float(ma250)),
            breadth,
            threshold,
        ),
        "ret1_valid": valid,
        "ret1_up": up,
        "ret1_down": down,
        "ret1_flat": flat,
        "ret1_up_ratio": round(up / valid, 6) if valid else None,
        "ret1_down_ratio": round(down / valid, 6) if valid else None,
        "ret1_flat_ratio": round(flat / valid, 6) if valid else None,
        "median_ret1": live.get("median_pct"),
        "up_ratio_ma10": live.get("up_ratio_ma10"),
        "hs300_vol20": live.get("hs300_vol20"),
        "theme_share_growth20": live.get("theme_share_growth20"),
        "intraday": True,
    }


@router.get("/live")
def live() -> dict[str, Any]:
    conn = get_conn()
    snapshot = macro_intraday.snapshot(conn, read_only=True)
    snapshot["provisional"] = _provisional_row(get_macro_api().history(), snapshot)
    return snapshot
