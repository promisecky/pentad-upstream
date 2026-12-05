"""从账本日度持仓派生官方净值。

三策略共用：nav 只由 `positions_start_by_day`（当日开盘后权重）与收盘价决定，
与账本展示、周/月汇总同一个事实源。
"""

from __future__ import annotations

import sqlite3
from typing import Any

EPS = 1e-9


def _close(conn: sqlite3.Connection, code: str, day: str) -> float | None:
    row = conn.execute("SELECT close FROM etf_daily WHERE code=? AND date=?", (code, day)).fetchone()
    return float(row[0]) if row and row[0] is not None else None


def nav_from_positions(
    conn: sqlite3.Connection,
    positions_start_by_day: dict[str, list[dict[str, Any]]],
    calendar: list[str],
    start: str,
    end: str,
) -> list[dict[str, Any]]:
    dates = [day for day in calendar if start <= day <= end]
    if not dates:
        return []
    rows: list[dict[str, Any]] = [{"date": dates[0], "nav": 1.0, "daily_return": None, "drawdown": 0.0}]
    nav = 1.0
    peak = 1.0
    for index in range(1, len(dates)):
        day = dates[index]
        previous = dates[index - 1]
        daily = 0.0
        for position in positions_start_by_day.get(day, []):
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
