"""进攻目标：TOP5 + TOP15 缓冲，等权。

行情/排名已由事实层筛选；这里只做“保留谁、卖谁、补谁”的纯规则。
"""

from __future__ import annotations

from collections.abc import Sequence

from app.finance.rankings.constants import HOLD_BUFFER_RANK, HOLD_TOP
from app.finance.rankings.scoring.core.rebalance import rebalance


def build_attack_target(
    held_codes: Sequence[str],
    ranked_codes: Sequence[str],
) -> list[str]:
    """复用一个 canonical rebalance 函数：rank 1..15 保留，池外/掉出卖出，空位按 rank 补足。"""
    return rebalance(list(held_codes), list(ranked_codes), top=HOLD_TOP, buffer=HOLD_BUFFER_RANK)


def equal_weights(codes: Sequence[str]) -> dict[str, float]:
    """进攻目标等权；与现有节点目标 round(1/n, 8) 同口径。"""
    if not codes:
        return {}
    weight = round(1 / len(codes), 8)
    return {str(code): weight for code in codes}


def scale_weights(weights: dict[str, float], exposure: float) -> dict[str, float]:
    """按 overlay 暴露缩放目标权重；其余部分由账本自动留作现金。"""
    value = min(1.0, max(0.0, float(exposure)))
    if value >= 1.0:
        return dict(weights)
    return {code: round(weight * value, 8) for code, weight in weights.items()}
