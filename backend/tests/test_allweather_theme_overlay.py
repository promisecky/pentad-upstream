"""v5 行业/主题 ETF 份额过热 overlay：纯函数、引擎缩放与持久化。"""

from __future__ import annotations

import math

from app.finance.allweather.engine.models import (
    ATTACK,
    AttackDay,
    AttackRank,
    DayFacts,
    EngineState,
    Holding,
    MacroDay,
    Quote,
    initial_state,
)
from app.finance.allweather.engine.step import step_day
from app.finance.allweather.engine.theme_overlay import (
    THEME_MULTIPLIER_FLOOR,
    causal_percentile_ranks,
    is_industry_theme_etf,
    map_theme_rank_to_multiplier,
    smooth_theme_multipliers,
)


def test_theme_classification_and_mapping() -> None:
    assert is_industry_theme_etf("指数型-股票", "半导体ETF华宝")
    assert is_industry_theme_etf("指数型-股票", "红利低波ETF华泰柏瑞") is False
    assert is_industry_theme_etf("指数型-股票", "恒生科技ETF") is False
    assert is_industry_theme_etf("指数型-固收", "国债ETF国泰") is False
    assert map_theme_rank_to_multiplier(None) == 1.0
    assert map_theme_rank_to_multiplier(0.80) == 1.0
    assert map_theme_rank_to_multiplier(1.0) == THEME_MULTIPLIER_FLOOR
    assert math.isclose(map_theme_rank_to_multiplier(0.90), 0.75, abs_tol=1e-9)


def test_theme_rank_and_smoothing_are_causal() -> None:
    values = [1.0, 2.0, 3.0, 4.0]
    ranks = causal_percentile_ranks(values, window=3, min_obs=3)
    assert ranks[:2] == [None, None]
    assert ranks[2] == 1.0
    assert ranks[3] == 1.0
    smoothed = smooth_theme_multipliers([1.0, 0.5, 0.5, 0.5], window=3)
    assert math.isclose(smoothed[0], 1.0)
    assert math.isclose(smoothed[1], 0.75)
    assert math.isclose(smoothed[2], 2.0 / 3.0)
    assert math.isclose(smoothed[3], 0.5)


def _attack_state() -> EngineState:
    holdings = (
        Holding("A", "A", 0.4, 1.0, "2015-01-05", "2015-01-05"),
        Holding("B", "B", 0.4, 1.0, "2015-01-05", "2015-01-05"),
    )
    return EngineState(
        date="2015-01-05",
        state=ATTACK,
        holdings=holdings,
        cash_weight=0.2,
        nav=1.0,
        last_rebalance_date="2015-01-05",
        segment_start_date="2015-01-05",
        segment_start_nav=1.0,
        overlay_exposure=0.8,
    )


def test_step_day_multiplies_overlay_and_theme_multiplier_on_attack_target() -> None:
    calendar = ("2015-01-05", "2015-01-06")
    ranks = tuple(AttackRank(f"C{i}", i) for i in range(1, 6))
    quotes = {row.code: Quote(row.code, 1.0, "2015-01-05", False) for row in ranks}
    facts = DayFacts(
        date="2015-01-05",
        calendar=calendar,
        macro=MacroDay(date="2015-01-05", risk_condition=False),
        attack=AttackDay("2015-01-05", "ok", ranks, "2015-01-05"),
        defense=None,
        quotes=quotes,
        names={},
        overlay_vol20=0.10,  # path target 1.0；prev 0.8 -> 0.9
        theme_risk_multiplier=0.5,
    )
    result = step_day(_attack_state(), facts)
    assert result.reason == "attack_rotate"
    assert result.overlay_exposure == 0.9
    assert result.theme_risk_multiplier == 0.5
    # 进攻目标 = 路径信号 0.9 × 结构乘数 0.5 = 0.45
    assert math.isclose(sum(row.weight for row in result.positions), 0.45, abs_tol=1e-8)
    assert math.isclose(result.cash_weight, 0.55, abs_tol=1e-8)


def test_step_day_default_theme_multiplier_keeps_v4_behavior() -> None:
    calendar = ("2015-01-05",)
    ranks = tuple(AttackRank(f"C{i}", i) for i in range(1, 6))
    quotes = {row.code: Quote(row.code, 1.0, "2015-01-05", False) for row in ranks}
    facts = DayFacts(
        date="2015-01-05",
        calendar=calendar,
        macro=MacroDay(date="2015-01-05", risk_condition=False),
        attack=AttackDay("2015-01-05", "ok", ranks, "2015-01-05"),
        defense=None,
        quotes=quotes,
        names={},
        overlay_vol20=0.10,
    )
    result = step_day(initial_state(overlay_exposure=0.8), facts)
    assert result.theme_risk_multiplier == 1.0
    assert math.isclose(sum(row.weight for row in result.positions), 0.9, abs_tol=1e-8)


def test_store_persists_theme_risk_multiplier() -> None:
    import sqlite3

    from app.composition import ensure_schemas
    from app.finance.allweather.data.store import save_day

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    ensure_schemas(conn)
    calendar = ("2015-01-05",)
    ranks = tuple(AttackRank(f"C{i}", i) for i in range(1, 6))
    quotes = {row.code: Quote(row.code, 1.0, "2015-01-05", False) for row in ranks}
    facts = DayFacts(
        date="2015-01-05",
        calendar=calendar,
        macro=MacroDay(date="2015-01-05", risk_condition=False),
        attack=AttackDay("2015-01-05", "ok", ranks, "2015-01-05"),
        defense=None,
        quotes=quotes,
        names={},
        overlay_vol20=0.10,
        theme_risk_multiplier=0.75,
    )
    result = step_day(initial_state(), facts)
    save_day(conn, result, "allweather-v5")
    row = conn.execute(
        "SELECT theme_risk_multiplier FROM allweather_state_daily WHERE date='2015-01-05'"
    ).fetchone()
    assert row["theme_risk_multiplier"] == 0.75
    conn.close()
