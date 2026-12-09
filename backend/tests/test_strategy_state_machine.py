"""三策略状态机：核心规则单测。"""

from __future__ import annotations

from domains.entities import StrategyId, StrategyStateKind
from domains.strategy.state_machine import StrategyContext, transition


def ctx(day: str, *, node: bool = False, gate: bool = False, risk: bool = False) -> StrategyContext:
    return StrategyContext(day, day if node else None, gate, risk)


def test_gated_cash_when_below_ma250() -> None:
    assert (
        transition(StrategyId.GATED, StrategyStateKind.NORMAL, ctx("2026-01-02", gate=False)).state
        == StrategyStateKind.CASH
    )
    assert (
        transition(StrategyId.GATED, StrategyStateKind.CASH, ctx("2026-01-03", gate=True)).state
        == StrategyStateKind.NORMAL
    )


def test_defense_triggers_midweek_and_locks_until_node() -> None:
    t = transition(StrategyId.DEFENSE, StrategyStateKind.NORMAL, ctx("2026-01-05", risk=True))
    assert t.state == StrategyStateKind.DEFENSE
    assert t.defense_trigger == "2026-01-05"
    # 周中风险解除也不能恢复
    locked = transition(StrategyId.DEFENSE, StrategyStateKind.DEFENSE, ctx("2026-01-06", risk=False), t.defense_trigger)
    assert locked.state == StrategyStateKind.DEFENSE


def test_defense_recovers_only_at_node() -> None:
    at_node = transition(
        StrategyId.DEFENSE, StrategyStateKind.DEFENSE, ctx("2026-01-09", node=True, risk=False), "2026-01-05"
    )
    assert at_node.state == StrategyStateKind.NORMAL
    assert at_node.defense_trigger is None


def test_defense_retriggers_after_reopen() -> None:
    reopened = transition(
        StrategyId.DEFENSE, StrategyStateKind.DEFENSE, ctx("2026-01-09", node=True, risk=False), "2026-01-05"
    )
    again = transition(StrategyId.DEFENSE, reopened.state, ctx("2026-01-12", risk=True))
    assert again.state == StrategyStateKind.DEFENSE
    assert again.defense_trigger == "2026-01-12"
