"""今日读模型公共工具：服务端时间、交易日与固定调仓日历字段。"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from typing import Any

from app.core.db import get_conn
from app.finance.allweather.engine.calendar import (
    is_entry_node,
    is_rebalance_node,
    next_entry_node,
    next_rebalance_node,
    trading_days_between,
)
from app.finance.allweather.reasons import reason_text
from app.finance.calendar.api import get_api as get_calendar_api


def _now(now: datetime | None = None) -> datetime:
    return now or datetime.now()


def _today(moment: datetime) -> str:
    return moment.date().isoformat()


def rebalance_calendar(today: str) -> dict[str, Any]:
    """今日是否为轮动/允许建仓节点 + 下一个节点；非交易日只给日期，不给剩余交易日。"""
    calendar = get_calendar_api()
    dates = tuple(calendar.all_dates())
    is_trading = calendar.is_trading_day(today)
    is_rebalance_day = bool(
        is_trading and today in dates and is_rebalance_node(dates, today)
    )
    is_entry_day = bool(
        is_trading and today in dates and is_entry_node(dates, today)
    )
    base = today if is_trading else calendar.last_trading_day(today)
    next_date = next_rebalance_node(dates, base) if base else None
    next_entry_date = next_entry_node(dates, base) if base else None
    remaining = (
        trading_days_between(dates, base, next_date)
        if base and next_date and base == today
        else None
    )
    entry_remaining = (
        trading_days_between(dates, base, next_entry_date)
        if base and next_entry_date and base == today
        else None
    )
    from bisect import bisect_left

    # 月历网格标记：上月首日至下月末的全部交易日；过去在日历上画事实（换仓日志），
    # 未来只画网格资格（🔁 轮动日 / ● 偶数日），不预测宏观。
    grid_days: list[dict[str, Any]] = []
    if dates:
        today_d = datetime.strptime(today, "%Y-%m-%d").date()
        first_this = today_d.replace(day=1)
        prev_first = (first_this - timedelta(days=1)).replace(day=1)
        after_next_first = (first_this + timedelta(days=31 * 3)).replace(day=1)
        lo, hi = prev_first.isoformat(), after_next_first.isoformat()
        i = bisect_left(dates, lo)
        while i < len(dates) and dates[i] < hi:
            day = dates[i]
            grid_days.append(
                {
                    "date": day,
                    "is_rebalance": bool(is_rebalance_node(dates, day)),
                    "is_entry": bool(is_entry_node(dates, day)),
                }
            )
            i += 1
    # 最近实际换仓事实日志（官方账本，只读）：日期、当时牛熊、状态转移与进出标的，
    # 供日历“换”标记点开详情弹窗。
    recent_rebalances: list[dict[str, Any]] = []
    try:
        conn = get_conn()
        rows = conn.execute(
            "SELECT date, reason, regime, state_before, state FROM allweather_state_daily "
            "WHERE is_rebalance=1 ORDER BY date DESC LIMIT 5",
        ).fetchall()
        days = [str(row["date"])[:10] for row in rows]
        trades_by_day: dict[str, list[Any]] = {day: [] for day in days}
        if days:
            placeholders = ",".join("?" for _ in days)
            for trade in conn.execute(
                f"SELECT date, code, name, action, prev_weight, target_weight "
                f"FROM allweather_trade_ledger WHERE date IN ({placeholders})",
                tuple(days),
            ):
                trades_by_day.setdefault(str(trade["date"])[:10], []).append(trade)
        for row in rows:
            day = str(row["date"])[:10]
            added: list[dict[str, Any]] = []
            removed: list[dict[str, Any]] = []
            for trade in trades_by_day.get(day, []):
                action = str(trade["action"])
                if action == "buy" and float(trade["prev_weight"] or 0) <= 1e-6:
                    added.append({"code": str(trade["code"]), "name": trade["name"]})
                elif action == "sell" and float(trade["target_weight"] or 0) <= 1e-6:
                    removed.append({"code": str(trade["code"]), "name": trade["name"]})
            recent_rebalances.append(
                {
                    "date": day,
                    "reason": str(row["reason"]),
                    "reason_text": reason_text(str(row["reason"])),
                    "regime": row["regime"],
                    "state_before": row["state_before"],
                    "state": row["state"],
                    "added": added[:4],
                    "removed": removed[:4],
                }
            )
    except sqlite3.Error:
        recent_rebalances = []
    return {
        "is_rebalance_day": is_rebalance_day,
        "next_rebalance_date": next_date,
        "trading_days_to_rebalance": remaining,
        "is_entry_day": is_entry_day,
        "next_entry_date": next_entry_date,
        "trading_days_to_entry": entry_remaining,
        "grid_days": grid_days,
        "recent_rebalances": recent_rebalances,
    }
