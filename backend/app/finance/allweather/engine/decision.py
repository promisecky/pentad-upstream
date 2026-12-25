"""全天候状态机与 S6.4.0 轮动/建仓节点决策（纯函数，不碰价格和目标权重）。"""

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
    allow_entry: bool,
    *,
    bear_target: str = DEFENSE,
) -> Decision:
    """只回答“今天是否调仓、调到什么状态”，不构建目标、不碰价格。

    节点语义（S6.4.0）：
    - `is_due` 是 6 日轮动节点（偏移 4），同状态轮动/防御再平衡只在轮动节点执行；
    - `allow_entry` 是偶数允许建仓/转攻节点，现金首次建仓与防御转攻只在允许日执行；
    - 进攻遇熊立即转防御（`bear_target=DEFENSE`）或转现金（`bear_target=CASH`）；
    - 现金在熊市且 `bear_target=CASH` 时继续持币，即使当天是偶数允许日；
    - 临时切换不移动后续轮动/建仓节点。
    """
    if regime is None:
        return Decision(prev_state.state, False, "blocked_macro_missing")

    if prev_state.state == CASH:
        if regime == BEAR and bear_target == CASH:
            return Decision(CASH, False, "bear_cash_hold")
        if not allow_entry:
            return Decision(CASH, False, "initial_hold")
        return Decision(DEFENSE if regime == BEAR else ATTACK, True, "initial_buy")

    if prev_state.state == ATTACK:
        if regime == BEAR:
            if bear_target == CASH:
                return Decision(CASH, True, "cash_enter")
            return Decision(DEFENSE, True, "defense_enter")
        if is_due:
            return Decision(ATTACK, True, "attack_rotate")
        return Decision(ATTACK, False, "attack_hold")

    if prev_state.state == DEFENSE:
        if regime == BEAR:
            if is_due:
                return Decision(DEFENSE, True, "defense_rebalance")
            return Decision(DEFENSE, False, "defense_hold")
        if allow_entry:
            return Decision(ATTACK, True, "defense_exit")
        return Decision(DEFENSE, False, "defense_hold_bull")

    return Decision(prev_state.state, False, "blocked_unknown_state")
