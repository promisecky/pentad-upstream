"""日频执行引擎：节点不是持有承诺，风险触发要截断当前段落。"""
from __future__ import annotations

from domain.entities import StrategyStateKind
from domain.execution import Holding, run_defense

DATES = ["2026-09-09", "2026-09-10", "2026-09-11", "2026-09-16"]
PRICES = {
    "A": {"2026-09-09": 1.0, "2026-09-10": 0.9, "2026-09-11": 0.8, "2026-09-16": 0.7},
    "B": {"2026-09-09": 1.0, "2026-09-10": 0.95, "2026-09-11": 0.9, "2026-09-16": 0.8},
    "C": {"2026-09-09": 1.0, "2026-09-10": 1.0, "2026-09-11": 1.01, "2026-09-16": 1.02},
    "D": {"2026-09-09": 1.0, "2026-09-10": 1.0, "2026-09-11": 1.0, "2026-09-16": 1.0},
}
CORE = [Holding("A", 0.5), Holding("B", 0.5)]
DEF = [Holding("C", 0.4), Holding("D", 0.6)]


def test_midweek_trigger_truncates_core_and_starts_defense() -> None:
    result = run_defense(
        DATES,
        node_dates={"2026-09-09", "2026-09-16"},
        risk={"2026-09-09": False, "2026-09-10": True, "2026-09-11": False, "2026-09-16": True},
        core_by_node={"2026-09-09": CORE, "2026-09-16": CORE},
        defense_by_node={"2026-09-16": DEF},
        prices=PRICES,
    )
    assert [(s.state.value, s.start, s.end) for s in result.segments] == [
        ("normal", "2026-09-09", "2026-09-10"),
        ("defense", "2026-09-10", "2026-09-16"),
    ]
    assert result.trigger_date == "2026-09-10"
    assert result.nav[-1][1] != 1


def test_defense_recovers_only_at_node() -> None:
    # 09-11 risk 已解除，但必须锁到 09-16 节点才恢复。
    result = run_defense(
        DATES,
        node_dates={"2026-09-09", "2026-09-16"},
        risk={"2026-09-09": False, "2026-09-10": True, "2026-09-11": False, "2026-09-16": False},
        core_by_node={"2026-09-09": CORE, "2026-09-16": CORE},
        defense_by_node={"2026-09-16": DEF},
        prices=PRICES,
    )
    assert result.recover_date == "2026-09-16"
    assert result.segments[-1].state == StrategyStateKind.NORMAL
