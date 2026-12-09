"""三策略纯状态机：不读库、不取价，便于单测与回放。

时间语义：
- risk_day 由收盘宏观状态确认；
- 触发/切换在收盘确认，持仓从下一交易日生效；
- 防御触发后锁到下一个 5 日节点，节点才允许恢复；
- 节点之间不重新开仓。
"""
from __future__ import annotations

from dataclasses import dataclass

from domains.entities import StrategyId, StrategyStateKind


@dataclass(frozen=True)
class StrategyContext:
    signal_date: str
    node_date: str | None
    gate_above_ma250: bool
    risk_day: bool


@dataclass(frozen=True)
class StrategyTransition:
    state: StrategyStateKind
    reason: str
    defense_trigger: str | None = None


def transition(
    strategy_id: StrategyId,
    previous: StrategyStateKind,
    context: StrategyContext,
    defense_trigger: str | None = None,
) -> StrategyTransition:
    if strategy_id == StrategyId.CORE:
        return StrategyTransition(StrategyStateKind.NORMAL, "5日节点")

    if strategy_id == StrategyId.GATED:
        if context.gate_above_ma250:
            return StrategyTransition(StrategyStateKind.NORMAL, "ma250_above")
        return StrategyTransition(StrategyStateKind.CASH, "ma250_below_cash")

    if strategy_id == StrategyId.DEFENSE:
        # 节点之间：已防御则锁住，未防御则风险日立即触发，均不主动恢复。
        if context.node_date is None:
            if previous == StrategyStateKind.DEFENSE:
                return StrategyTransition(StrategyStateKind.DEFENSE, "defense_locked", defense_trigger)
            if context.risk_day:
                return StrategyTransition(StrategyStateKind.DEFENSE, "risk_trigger", context.signal_date)
            return StrategyTransition(StrategyStateKind.NORMAL, "normal")
        # 节点：风险仍在→继续防御；风险解除→恢复进攻策略。
        if context.risk_day:
            return StrategyTransition(StrategyStateKind.DEFENSE, "node_risk", defense_trigger or context.signal_date)
        return StrategyTransition(StrategyStateKind.NORMAL, "node_normal", None)
    raise ValueError(f"未知策略 {strategy_id}")
