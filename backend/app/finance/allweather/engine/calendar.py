"""交易日历的纯函数：只回答“隔了几个交易日”和“今天是不是固定调仓节点”。"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence

from app.finance.rankings.constants import CORE_ANCHOR, REBALANCE_EVERY
from app.finance.rankings.scoring.core.rebalance import should_rebalance


def trading_days_between(calendar: tuple[str, ...], start: str | None, end: str) -> int | None:
    """start 之后、end（含）之前的交易日数；start 为空或不在日历返回 None。

    last_rebalance 当天为 0，下一个交易日为 1；仅用于展示实际间隔，
    不再作为是否调仓的依据。
    """
    if not start:
        return None
    lo = bisect_left(calendar, start)
    hi = bisect_left(calendar, end)
    if lo >= len(calendar) or calendar[lo] != start or hi >= len(calendar) or calendar[hi] != end:
        return None
    return max(0, hi - lo)


def is_rebalance_node(
    calendar: Sequence[str],
    day: str,
    anchor: str = CORE_ANCHOR,
    step: int = REBALANCE_EVERY,
) -> bool:
    """固定五日网格节点：从 CORE_ANCHOR 起每 step 个交易日一个节点。

    与排名/core 共用同一网格；防御切换等临时交易不会移动后续节点。
    """
    return should_rebalance(calendar, day, anchor, step)


def next_rebalance_node(
    calendar: Sequence[str],
    day: str,
    anchor: str = CORE_ANCHOR,
    step: int = REBALANCE_EVERY,
) -> str | None:
    """day 之后的下一个固定调仓节点（严格未来）；日历不足或输入不在日历返回 None。"""
    idx = bisect_left(calendar, day)
    if idx >= len(calendar) or calendar[idx] != day:
        return None
    start = bisect_left(calendar, anchor)
    if start >= len(calendar) or calendar[start] != anchor:
        return None
    offset = (idx - start) % step
    nxt = idx + step - offset
    return calendar[nxt] if nxt < len(calendar) else None
