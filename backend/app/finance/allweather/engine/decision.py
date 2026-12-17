"""全天候状态机与固定调仓节点决策（纯函数，不碰价格和目标权重）。"""

from __future__ import annotations

from app.finance.allweather.engine.models import (
    ATTACK,
    BEAR,
    CASH,
    DEFENSE,
    Decision,
    EngineState,
)


def decide_day(
    prev_state: EngineState,
    regime: str | None,
    is_due: bool,
) -> Decision:
    """只回答“今天是否调仓、调到什么状态”，不构建目标、不碰价格。

    节点语义：
    - `is_due` 是固定五日网格节点，不随临时切换移动；
    - 现金初始买入、进攻轮动、防御再平衡、防御退出都只在节点执行；
    - 进攻遇熊是立即转防御，不走节点；
    - 防御在牛市且非节点时继续持有（`defense_hold_bull`），等下一节点退出。
    """
    if regime is None:
        return Decision(prev_state.state, False, "blocked_macro_missing")

    if prev_state.state == CASH:
        if not is_due:
            return Decision(CASH, False, "initial_hold")
        return Decision(DEFENSE if regime == BEAR else ATTACK, True, "initial_buy")

    if prev_state.state == ATTACK:
        if regime == BEAR:
            return Decision(DEFENSE, True, "defense_enter")
        if is_due:
            return Decision(ATTACK, True, "attack_rotate")
        return Decision(ATTACK, False, "attack_hold")

    if prev_state.state == DEFENSE:
        if regime == BEAR:
            if is_due:
                return Decision(DEFENSE, True, "defense_rebalance")
            return Decision(DEFENSE, False, "defense_hold")
        if is_due:
            return Decision(ATTACK, True, "defense_exit")
        return Decision(DEFENSE, False, "defense_hold_bull")

    return Decision(prev_state.state, False, "blocked_unknown_state")
