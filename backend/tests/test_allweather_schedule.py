"""全天候固定五日网格：调仓节点不随防御切换滚动。"""

from __future__ import annotations

from app.finance.allweather.engine.calendar import is_rebalance_node, next_rebalance_node
from app.finance.allweather.engine.models import (
    ATTACK,
    BEAR,
    BULL,
    CASH,
    DEFENSE,
    AttackDay,
    AttackRank,
    DayFacts,
    Decision,
    EngineState,
    MacroDay,
    Quote,
    initial_state,
)
from app.finance.allweather.engine.step import decide_day, step_day


def _state(state: str, last_rebalance: str | None = None) -> EngineState:
    return EngineState(
        date=None,
        state=state,
        holdings=(),
        cash_weight=1.0,
        nav=1.0,
        last_rebalance_date=last_rebalance,
        segment_start_date=last_rebalance,
        segment_start_nav=1.0,
    )


def test_rebalance_nodes_are_fixed_from_anchor() -> None:
    calendar = (
        "2015-01-05",
        "2015-01-06",
        "2015-01-07",
        "2015-01-08",
        "2015-01-09",
        "2015-01-12",
        "2015-01-13",
    )

    assert is_rebalance_node(calendar, "2015-01-05") is True
    assert is_rebalance_node(calendar, "2015-01-06") is False
    assert is_rebalance_node(calendar, "2015-01-12") is True


def test_next_rebalance_node_is_strictly_future() -> None:
    calendar = (
        "2015-01-05",
        "2015-01-06",
        "2015-01-07",
        "2015-01-08",
        "2015-01-09",
        "2015-01-12",
        "2015-01-13",
    )

    assert next_rebalance_node(calendar, "2015-01-05") == "2015-01-12"
    assert next_rebalance_node(calendar, "2015-01-06") == "2015-01-12"
    assert next_rebalance_node(calendar, "2015-01-12") is None
    assert next_rebalance_node(calendar, "2015-01-13") is None
    assert next_rebalance_node(calendar, "2015-01-02") is None
    assert next_rebalance_node(calendar, "2015-01-06", anchor="2014-01-01") is None


def test_cash_waits_for_fixed_node_before_initial_buy() -> None:
    cash = initial_state()

    assert decide_day(cash, BULL, False) == Decision(CASH, False, "initial_hold")
    assert decide_day(cash, BULL, True) == Decision(ATTACK, True, "initial_buy")
    assert decide_day(cash, BEAR, True) == Decision(DEFENSE, True, "initial_buy")


def test_defense_switch_does_not_shift_future_nodes() -> None:
    attack = _state(ATTACK, "2015-01-06")
    defense = _state(DEFENSE, "2015-01-06")

    assert decide_day(attack, BEAR, False) == Decision(DEFENSE, True, "defense_enter")
    assert decide_day(attack, BULL, False) == Decision(ATTACK, False, "attack_hold")
    assert decide_day(attack, BULL, True) == Decision(ATTACK, True, "attack_rotate")
    assert decide_day(defense, BULL, False) == Decision(DEFENSE, False, "defense_hold_bull")
    assert decide_day(defense, BULL, True) == Decision(ATTACK, True, "defense_exit")
    assert decide_day(defense, BEAR, False) == Decision(DEFENSE, False, "defense_hold")
    assert decide_day(defense, BEAR, True) == Decision(DEFENSE, True, "defense_rebalance")


def _facts(
    day: str,
    calendar: tuple[str, ...],
    *,
    attack_status: str,
    attack_ranks: tuple[AttackRank, ...] = (),
    quotes: dict[str, Quote] | None = None,
) -> DayFacts:
    return DayFacts(
        date=day,
        calendar=calendar,
        macro=MacroDay(date=day, risk_condition=False),
        attack=AttackDay(day, attack_status, attack_ranks, day),
        defense=None,
        quotes=quotes or {},
        names={},
    )


def test_step_day_holds_cash_until_node_then_buys() -> None:
    calendar = (
        "2015-01-05",
        "2015-01-06",
        "2015-01-07",
        "2015-01-08",
        "2015-01-09",
        "2015-01-12",
    )
    hold = step_day(
        initial_state(),
        _facts("2015-01-06", calendar, attack_status="empty"),
    )

    assert hold.state == CASH
    assert hold.is_due is False
    assert hold.is_rebalance is False
    assert hold.reason == "initial_hold"
    assert hold.nav == 1.0

    ranks = tuple(AttackRank(f"CODE{i}", i) for i in range(1, 6))
    quotes = {row.code: Quote(row.code, 1.0, "2015-01-12", False) for row in ranks}
    buy = step_day(
        hold.state_after,
        _facts("2015-01-12", calendar, attack_status="ok", attack_ranks=ranks, quotes=quotes),
    )

    assert buy.state == ATTACK
    assert buy.is_due is True
    assert buy.is_rebalance is True
    assert buy.reason == "initial_buy"
    assert {row.code for row in buy.positions} == {row.code for row in ranks}
