"""qfq 历史修正后的派生重算边界。

历史复权修正会影响从修正日开始的宏观/节点/日度记录/策略。日常增量链只接受
最近一小段窗口内联重算; 更大范围的修正（一次全量修复）必须走 shadow。
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right

INLINE_MAX_TRADING_DAYS = 20


def trading_day_span(calendar: list[str], start: str, end: str) -> int:
    """[start, end] 覆盖的交易日数; 日历缺失时按自然日上界保守返回。"""
    if not calendar:
        return INLINE_MAX_TRADING_DAYS + 1
    left = bisect_left(calendar, start)
    right = bisect_right(calendar, end)
    return max(1, right - left)


def should_rebuild_inline(calendar: list[str], since: str, end: str) -> bool:
    return trading_day_span(calendar, since, end) <= INLINE_MAX_TRADING_DAYS
