"""日频执行引擎：节点不是持有承诺，风险触发要截断当前段落。"""
from __future__ import annotations

import pytest

from domains.entities import StrategyStateKind
from domains.strategy.execution import Holding, run_defense

DATES = ["2026-09-09", "2026-09-10", "2026-09-11", "2026-09-16"]
PRICES = {
    "A": {"2026-09-09": 1.0, "2026-09-10": 0.9, "2026-09-11": 0.8, "2026-09-16": 0.7},
    "B": {"2026-09-09": 1.0, "2026-09-10": 0.95, "2026-09-11": 0.9, "2026-09-16": 0.8},
    "C": {"2026-09-09": 1.0, "2026-09-10": 1.0, "2026-09-11": 1.01, "2026-09-16": 1.02},
    "D": {"2026-09-09": 1.0, "2026-09-10": 1.0, "2026-09-11": 1.0, "2026-09-16": 1.0},
}
CORE = [Holding("A", 0.5), Holding("B", 0.5)]
DEF = [Holding("C", 0.4), Holding("D", 0.6)]
TRIGGER_DEF = [Holding("D", 1.0)]


def test_midweek_trigger_truncates_core_and_starts_defense() -> None:
    result = run_defense(
        DATES,
        node_dates={"2026-09-09", "2026-09-16"},
        risk={"2026-09-09": False, "2026-09-10": True, "2026-09-11": False, "2026-09-16": True},
        core_by_node={"2026-09-09": CORE, "2026-09-16": CORE},
        defense_by_node={"2026-09-16": DEF},
        defense_by_day={"2026-09-10": TRIGGER_DEF},
        prices=PRICES,
    )
    assert [(s.state.value, s.start, s.end) for s in result.segments] == [
        ("normal", "2026-09-09", "2026-09-10"),
        ("defense", "2026-09-10", "2026-09-16"),
    ]
    assert result.trigger_date == "2026-09-10"
    assert result.nav[-1][1] != 1


def test_midweek_trigger_uses_trigger_day_basket_not_next_node() -> None:
    # D 在 09-16 涨 10%: 用触发日篮子(D 100%)吃满, 用下一节点篮子(C/D)只吃 6.4%。
    prices = {**PRICES, "D": {**PRICES["D"], "2026-09-16": 1.1}}
    result = run_defense(
        DATES,
        node_dates={"2026-09-09", "2026-09-16"},
        risk={"2026-09-09": False, "2026-09-10": True, "2026-09-11": False, "2026-09-16": True},
        core_by_node={"2026-09-09": CORE, "2026-09-16": CORE},
        defense_by_node={"2026-09-16": DEF},
        defense_by_day={"2026-09-10": TRIGGER_DEF},
        prices=prices,
    )
    # 09-09→09-10 A/B 平均 -7.5%，之后 D 从 1.0 到 1.1。
    assert result.nav[-1][1] == pytest.approx(0.925 * 1.10, abs=1e-9)


def test_midweek_trigger_without_trigger_day_basket_stays_cash() -> None:
    prices = {**PRICES, "D": {**PRICES["D"], "2026-09-16": 1.1}}
    result = run_defense(
        DATES,
        node_dates={"2026-09-09", "2026-09-16"},
        risk={"2026-09-09": False, "2026-09-10": True, "2026-09-11": False, "2026-09-16": True},
        core_by_node={"2026-09-09": CORE, "2026-09-16": CORE},
        defense_by_node={"2026-09-16": DEF},
        prices=prices,
    )
    # 没有触发日篮子时不能借用下一节点; 09-10→09-16 空仓, 只保留 09-09→09-10 的 core 亏损。
    assert result.nav[-1][1] == pytest.approx(0.925, abs=1e-9)


def test_defense_recovers_only_at_node() -> None:
    # 09-11 risk 已解除，但必须锁到 09-16 节点才恢复。
    result = run_defense(
        DATES,
        node_dates={"2026-09-09", "2026-09-16"},
        risk={"2026-09-09": False, "2026-09-10": True, "2026-09-11": False, "2026-09-16": False},
        core_by_node={"2026-09-09": CORE, "2026-09-16": CORE},
        defense_by_node={"2026-09-16": DEF},
        defense_by_day={"2026-09-10": TRIGGER_DEF},
        prices=PRICES,
    )
    assert result.recover_date == "2026-09-16"
    assert result.segments[-1].state == StrategyStateKind.NORMAL
