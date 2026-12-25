"""今日读模型公共工具：服务端时间、交易日与固定调仓日历字段。"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from app.finance.allweather.engine.calendar import (
    is_entry_node,
    is_rebalance_node,
    next_entry_node,
    next_rebalance_node,
    trading_days_between,
)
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
    # 未来 10 个交易日的网格标记（含今天）：只标“有资格动手的日子”，不预测宏观；
    # 供今日页迷你日历一眼扫出下次轮动/允许日分布。
    from bisect import bisect_left

    upcoming: list[dict[str, Any]] = []
    if dates:
        start = bisect_left(dates, today)
        for day in dates[start : start + 10]:
            upcoming.append(
                {
                    "date": day,
                    "is_rebalance": bool(is_rebalance_node(dates, day)),
                    "is_entry": bool(is_entry_node(dates, day)),
                }
            )
    # 月历网格标记：上月首日至下月末的全部交易日（前端按月份渲染，非交易日无条目）；
    # 同样只标网格资格，不标“会不会动手”。
    grid_days: list[dict[str, Any]] = []
    if dates:
        today_d = datetime.strptime(today, "%Y-%m-%d").date()
        first_this = today_d.replace(day=1)
        prev_first = (first_this - timedelta(days=1)).replace(day=1)
        month_after_next = first_this + timedelta(days=31 * 3)
        after_next_first = month_after_next.replace(day=1)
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
    return {
        "is_rebalance_day": is_rebalance_day,
        "next_rebalance_date": next_date,
        "trading_days_to_rebalance": remaining,
        "is_entry_day": is_entry_day,
        "next_entry_date": next_entry_date,
        "trading_days_to_entry": entry_remaining,
        "upcoming": upcoming,
        "grid_days": grid_days,
    }
