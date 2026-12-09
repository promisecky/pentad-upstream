"""进攻策略换仓网格与缓冲带: 节点判定与目标持仓, 与评分计算(core.py)分开。

缓冲带口径: 已持有名字排名仍在前 HOLD_BUFFER_RANK 就继续持有, 空位按排名补足;
节点网格以 CORE_ANCHOR 为起点每 REBALANCE_EVERY 个交易日一个节点。两者同源,
改锚点必须 core_backfill 全量重建(见 core.py 的 CORE_ANCHOR 注释)。
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence

from domains.scoring.core.score import CORE_ANCHOR, HOLD_BUFFER_RANK, HOLD_TOP, REBALANCE_EVERY

NODE_CYCLE_LENGTH = REBALANCE_EVERY


def rebalance(
    held: Sequence[str],
    ranked: Sequence[str],
    top: int = HOLD_TOP,
    buffer: int = HOLD_BUFFER_RANK,
) -> list[str]:
    """已持有名字排名仍在前 buffer 就继续持有, 空位按排名补足。"""
    rank = {code: i for i, code in enumerate(ranked)}
    # 不在候选池里的持仓必须卖出；不能拿 len(ranked) 当缺省名次，否则当候选池
    # 本身少于 buffer（2015-2018 相对流动性下常见）时，掉出池子的持仓会被误留。
    kept = [c for c in held if rank.get(c, buffer) < buffer][:top]
    picked = set(kept)
    for code in ranked:
        if len(kept) >= top:
            break
        if code not in picked:
            kept.append(code)
            picked.add(code)
    return kept


def rebalance_excluding(
    held: Sequence[str],
    ranked: Sequence[str],
    banned: set[str],
    top: int = HOLD_TOP,
    buffer: int = HOLD_BUFFER_RANK,
) -> list[str]:
    """防御活跃节点：先把防御篮子从持仓与候选中剔除，再走缓冲带补足。

    先剔除再缓冲带，保证排名前 15 的防御名也会被卖出。
    """
    if not banned:
        return rebalance(held, ranked, top, buffer)
    return rebalance(
        [c for c in held if c not in banned],
        [c for c in ranked if c not in banned],
        top,
        buffer,
    )


def forced_exchange(
    held: Sequence[str],
    ranked: Sequence[str],
    basket: set[str],
    top: int = HOLD_TOP,
) -> tuple[list[str], list[str]]:
    """防御触发日强换：只卖与篮子重叠的持仓，空位按排名顺延篮子外标的（不套缓冲带）。"""
    overlap = [c for c in held if c in basket]
    if not overlap:
        return list(held), []
    kept = [c for c in held if c not in basket]
    fill = [c for c in ranked if c not in basket and c not in kept]
    return kept + fill[: max(0, top - len(kept))], overlap


def should_rebalance(
    calendar: Sequence[str],
    signal: str,
    anchor: str = CORE_ANCHOR,
    step: int = REBALANCE_EVERY,
) -> bool:
    idx = calendar.index(signal)
    start = bisect_left(calendar, anchor)
    return (idx - start) % step == 0


def next_rebalance(
    calendar: Sequence[str],
    signal: str,
    anchor: str = CORE_ANCHOR,
    step: int = REBALANCE_EVERY,
) -> str | None:
    idx = calendar.index(signal)
    start = bisect_left(calendar, anchor)
    nxt = idx + step - (idx - start) % step
    return calendar[nxt] if nxt < len(calendar) else None


def cycle_day(calendar: Sequence[str], signal: str, day: str) -> int | None:
    """节点周期进度：节点日 0，之后按交易日递增并 clamp 到节点长度。"""
    if not signal or signal not in calendar:
        return None
    if day <= signal:
        return 0
    count = sum(1 for current in calendar if signal < current <= day)
    return min(count, NODE_CYCLE_LENGTH)


def rebalance_nodes(calendar: Sequence[str], start: str = CORE_ANCHOR, end: str | None = None) -> list[str]:
    """从锚点起每 step 个交易日一个换仓节点, 与 should_rebalance 判定同源。"""
    idx = bisect_left(calendar, start)
    nodes = calendar[idx::REBALANCE_EVERY]
    return [d for d in nodes if end is None or d <= end]
