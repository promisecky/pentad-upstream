"""全天候牛熊分类：danger 象限叠加短期恐慌出清过滤。"""

from __future__ import annotations

import sqlite3

from app.composition import ensure_schemas
from app.finance.allweather.data.facts import FactsRepository
from app.finance.allweather.engine.models import ATTACK, BEAR, BULL, DEFENSE, MacroDay
from app.finance.allweather.engine.regime import classify_regime
from app.finance.allweather.runtime.preview import _macro_for_snapshot


def _macro(*, risk: bool, up10: float | None) -> MacroDay:
    return MacroDay(date="2026-01-05", risk_condition=risk, up_ratio_ma10=up10)


def test_regime_bear_requires_danger_and_not_panic_exhausted() -> None:
    assert classify_regime(None) is None
    assert classify_regime(_macro(risk=False, up10=0.20)) == BULL
    assert classify_regime(_macro(risk=True, up10=0.36)) == BEAR
    # 进攻/现金转入防御：<=35% 视为极端恐慌出清，不新开防御。
    assert classify_regime(_macro(risk=True, up10=0.35), ATTACK) == BULL
    assert classify_regime(_macro(risk=True, up10=0.33), ATTACK) == BULL
    # 已在防御：滞回阈值 30%，33% 仍为熊市，避免边界来回切换。
    assert classify_regime(_macro(risk=True, up10=0.33), DEFENSE) == BEAR
    assert classify_regime(_macro(risk=True, up10=0.30), DEFENSE) == BULL
    # 缺少过滤器字段时保持原风险条件口径。
    assert classify_regime(_macro(risk=True, up10=None)) == BEAR


def test_facts_repository_builds_rolling_up_ratio_ma10() -> None:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    ensure_schemas(conn)
    ratios = [0.40, 0.45, 0.50, 0.55, 0.60, 0.35, 0.30, 0.25, 0.20, 0.10, 0.50]
    with conn:
        conn.executemany(
            "INSERT INTO fact_macro_daily "
            "(signal_date, hs300_below_ma250, breadth_threshold, risk_condition, ret1_up_ratio) "
            "VALUES (?, 1, 0.3, 1, ?)",
            [(f"2026-01-{index + 1:02d}", ratio) for index, ratio in enumerate(ratios)],
        )
    repo = FactsRepository(conn)
    assert repo.up_ratio_ma10("2026-01-04") is None
    assert repo.up_ratio_ma10("2026-01-05") == 0.5
    assert repo.up_ratio_ma10("2026-01-10") == 0.37
    # 第 11 天只保留最近 10 期（02..11 日）。
    assert repo.up_ratio_ma10("2026-01-11") == 0.38
    macro = repo._macro("2026-01-11")
    assert macro is not None and macro.up_ratio_ma10 == 0.38
    # 盘中预估：前 9 期 + 当日上涨占比。
    assert repo.projected_up_ratio_ma10("2026-01-12", 0.50) == 0.385
    assert repo.projected_up_ratio_ma10("2026-01-12", None) is None
    conn.close()


def test_preview_macro_projects_up_ratio_ma10_from_intraday_up_ratio() -> None:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    ensure_schemas(conn)
    dates = [f"2026-01-{index + 1:02d}" for index in range(9)]
    with conn:
        conn.executemany(
            "INSERT INTO fact_macro_daily "
            "(signal_date, hs300_close, hs300_ma250, hs300_below_ma250, breadth60, "
            " breadth_threshold, risk_condition, ret1_up_ratio) "
            "VALUES (?, 3900, 4000, 1, 0.2, 0.3, 1, 0.30)",
            [(day,) for day in dates],
        )
    repo = FactsRepository(conn)
    market = {
        "trade_date": "2026-01-10",
        "live": True,
        "breadth60": 0.2,
        "hs300": {"price": 3900.0},
        "up": 2,
        "down": 8,
        "flat": 0,
    }
    macro, source = _macro_for_snapshot(conn, "2026-01-10", market, repo)
    assert source == "intraday_projected"
    assert macro is not None
    assert macro.risk_condition is True
    assert macro.up_ratio_ma10 == 0.29
    assert classify_regime(macro) == BULL
    conn.close()
