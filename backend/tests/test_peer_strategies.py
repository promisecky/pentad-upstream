"""纯进攻 / 纯防守伴生策略：强制状态、存储与记录页读模型测试。"""

from __future__ import annotations

import math
import sqlite3

from app.composition import ensure_schemas
from app.core.contracts import TREASURY_CODE
from app.finance.allweather.data.store import (
    PURE_ATTACK,
    PURE_DEFENSE,
    delete_strategy_range,
    history_revision,
    load_strategy_checkpoint,
    save_strategy_results,
)
from app.finance.allweather.engine.models import (
    AttackDay,
    AttackRank,
    DayFacts,
    DefenseCandidate,
    DefenseDay,
    MacroDay,
    Quote,
    initial_state,
)
from app.finance.allweather.runtime.peers import step_peer_day

CALENDAR = ("2015-01-05",)


def _day_facts(*, risk_condition: bool) -> DayFacts:
    attack_ranks = tuple(AttackRank(f"C{i}", i) for i in range(1, 6))
    defense = (
        DefenseCandidate("D1", 1, "D1", 1.0, True, vol=0.20),
        DefenseCandidate("D2", 2, "D2", 0.9, True, vol=0.30),
    )
    codes = [row.code for row in attack_ranks] + ["D1", "D2", TREASURY_CODE]
    return DayFacts(
        date="2015-01-05",
        calendar=CALENDAR,
        macro=MacroDay(
            date="2015-01-05",
            risk_condition=risk_condition,
            breadth60=0.20 if risk_condition else 0.80,
            breadth_threshold=0.30,
            up_ratio_ma10=0.50 if risk_condition else 0.60,
            hs300_close=4000.0,
            hs300_ma250=4200.0 if risk_condition else 3800.0,
            hs300_below_ma250=risk_condition,
        ),
        attack=AttackDay("2015-01-05", "ok", attack_ranks, "2015-01-05"),
        defense=DefenseDay("2015-01-05", "ok", defense, "2015-01-05"),
        quotes={code: Quote(code, 1.0, "2015-01-05", False) for code in codes},
        names={code: code for code in codes},
        overlay_vol20=0.10,
    )


def test_pure_attack_forces_bull_even_in_actual_bear_macro() -> None:
    result, state = step_peer_day(initial_state(), _day_facts(risk_condition=True), PURE_ATTACK)
    assert result.state == "attack"
    assert result.reason == "initial_buy"
    assert result.is_rebalance is True
    assert state.state == "attack"
    # 展示回实际宏观，但策略仍按强制牛市决策
    assert result.macro is not None and result.macro.risk_condition is True
    assert result.regime == "bear"
    assert math.isclose(sum(row.weight for row in result.positions), 1.0, abs_tol=1e-8)


def test_pure_defense_forces_bear_even_in_actual_bull_macro() -> None:
    result, state = step_peer_day(initial_state(), _day_facts(risk_condition=False), PURE_DEFENSE)
    assert result.state == "defense"
    assert result.reason == "initial_buy"
    assert result.is_rebalance is True
    assert state.state == "defense"
    assert result.macro is not None and result.macro.risk_condition is False
    assert result.regime == "bull"
    codes = {row.code for row in result.positions}
    assert {"D1", "D2", TREASURY_CODE}.issubset(codes)


def test_peer_store_roundtrip_and_history_revision() -> None:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    ensure_schemas(conn)
    initial_rev = history_revision(conn)
    result, _ = step_peer_day(initial_state(), _day_facts(risk_condition=False), PURE_ATTACK)
    save_strategy_results(conn, PURE_ATTACK, [result], "allweather-v8")
    row = conn.execute(
        "SELECT strategy, date, state, nav, rule_version FROM strategy_state_daily"
    ).fetchone()
    assert (row["strategy"], row["date"], row["state"], row["rule_version"]) == (
        PURE_ATTACK,
        "2015-01-05",
        "attack",
        "allweather-v8",
    )
    checkpoint = load_strategy_checkpoint(conn, PURE_ATTACK, "2015-01-06")
    assert checkpoint is not None and checkpoint.date == "2015-01-05"
    assert checkpoint.state == "attack"
    assert {h.code for h in checkpoint.holdings} == {f"C{i}" for i in range(1, 6)}
    assert history_revision(conn) == initial_rev
    delete_strategy_range(conn, PURE_ATTACK, "2015-01-05", "2015-01-05")
    remaining = conn.execute(
        "SELECT COUNT(*) FROM strategy_state_daily WHERE strategy=?", (PURE_ATTACK,)
    ).fetchone()[0]
    assert remaining == 0
    conn.close()


def test_records_overview_attaches_peer_navs_and_strategy_series() -> None:
    from app.application.queries import records as records_query
    from app.core.db import get_conn

    ensure_schemas()
    conn = get_conn()
    with conn:
        for day, nav, attack_nav, defense_nav in (
            ("2024-03-01", 1.00, 1.00, 1.00),
            ("2024-03-04", 1.02, 1.05, 1.001),
        ):
            conn.execute(
                "INSERT OR REPLACE INTO allweather_state_daily "
                "(date, state_before, state, reason, nav, rule_version, created_at) "
                "VALUES (?, 'attack', 'attack', 'attack_hold', ?, 'test', '2024-03-04 18:30:00')",
                (day, nav),
            )
            for strategy, value in ((PURE_ATTACK, attack_nav), (PURE_DEFENSE, defense_nav)):
                conn.execute(
                    "INSERT OR REPLACE INTO strategy_state_daily "
                    "(strategy, date, state_before, state, reason, nav, rule_version, created_at) "
                    "VALUES (?, ?, 'attack', 'attack', 'attack_hold', ?, 'test', '2024-03-04 18:30:00')",
                    (strategy, day, value),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO strategy_pnl_daily "
                    "(strategy, date, code, name, sleeve, weight_start, contribution) "
                    "VALUES (?, ?, '519300', '测试ETF', 'attack', 0.2, 0.001)",
                    (strategy, day),
                )
    data = records_query.overview("2024-03-01", "2024-03-04")
    assert data["count"] == 2
    assert abs(data["rows"][0]["pure_attack_nav"] - 1.0) < 1e-9
    assert abs(data["rows"][1]["pure_attack_nav"] - 1.05) < 1e-9
    assert abs(data["rows"][1]["pure_defense_nav"] - 1.001) < 1e-9
    assert abs(data["rows"][1]["drawdown"]) < 1e-9

    attack = records_query.strategy_overview(PURE_ATTACK, "2024-03-01", "2024-03-04")
    assert attack["count"] == 2
    assert abs(attack["rows"][1]["nav"] / attack["start_nav"] - 1.05) < 1e-9
    assert len(attack["rows"][0]["pnl"]) == 1
    assert attack["rows"][0]["pnl"][0]["code"] == "519300"
    try:
        records_query.strategy_overview("bad", "2024-03-01", "2024-03-04")
    except ValueError:
        pass
    else:  # pragma: no cover
        raise AssertionError("invalid strategy should raise ValueError")
