"""全天候 preview 与正式单日路径的空排名口径一致性测试。"""

from __future__ import annotations

import sqlite3

from app.composition import ensure_schemas
from app.finance.allweather import ALLWEATHER_RULE_VERSION
from app.finance.allweather.data.facts import FactsRepository
from app.finance.allweather.engine.models import (
    AttackDay,
    AttackRank,
    DefenseDay,
    initial_state,
)
from app.finance.allweather.runtime.pipeline import run_day_if_stale
from app.finance.allweather.runtime.preview import (
    PreviewMarketInput,
    PreviewRequest,
    build_today_preview,
)
from app.finance.allweather.runtime.preview.facts import (
    _attack_day,
    _defense_day,
    _macro_for_snapshot,
    _quotes,
)
from app.finance.allweather.runtime.preview.models import PreviewRankingPayload
from app.finance.rankings.constants import ATTACK_RULE_VERSION, DEFENSE_RULE_VERSION

DAY = "2015-01-05"


def _empty_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    ensure_schemas(conn)
    with conn:
        conn.execute("INSERT INTO trade_calendar (date) VALUES (?)", (DAY,))
        conn.execute(
            "INSERT INTO fact_macro_daily "
            "(signal_date, hs300_close, hs300_ma250, hs300_below_ma250, breadth60, "
            " breadth_threshold, risk_condition, ret1_valid, ret1_up, ret1_down, ret1_flat, "
            " median_ret1, up_ratio_ma10, generated_at) "
            "VALUES (?, 4000, 3000, 0, 1.0, 0.3, 0, 2, 2, 0, 0, 0.0, 0.6, ?)",
            (DAY, f"{DAY} 18:30:00"),
        )
        conn.execute(
            "INSERT INTO index_daily (date, code, close) VALUES (?, '000300', 4000)",
            (DAY,),
        )
        conn.executemany(
            "INSERT INTO ranking_run "
            "(strategy, signal_date, status, rows_total, universe, rule_version, data_through, generated_at) "
            "VALUES (?, ?, 'empty', 0, 0, ?, ?, ?)",
            [
                ("attack", DAY, ATTACK_RULE_VERSION, DAY, f"{DAY} 18:30:00"),
                ("defense", DAY, DEFENSE_RULE_VERSION, DAY, f"{DAY} 18:30:00"),
            ],
        )
    return conn


def _empty_payload() -> dict:
    return {"trade_date": DAY, "live": False, "rows": []}


def test_empty_ranking_payload_is_empty_not_missing() -> None:
    present_attack, _ = _attack_day(
        DAY, PreviewRankingPayload.from_payload(_empty_payload())
    )
    missing_attack, _ = _attack_day(DAY, PreviewRankingPayload.from_payload(None))
    present_defense, _ = _defense_day(
        DAY, PreviewRankingPayload.from_payload(_empty_payload())
    )
    missing_defense, _ = _defense_day(DAY, PreviewRankingPayload.from_payload(None))

    assert present_attack.status == "empty"
    assert missing_attack.status == "missing"
    assert present_defense.status == "empty"
    assert missing_defense.status == "missing"


def test_preview_matches_run_day_if_stale_on_empty_attack_ranking() -> None:
    conn = _empty_conn()
    summary = run_day_if_stale(conn, DAY)
    assert summary["data_status"] == "blocked"
    official = conn.execute(
        "SELECT state, reason, is_rebalance, data_status, data_note "
        "FROM allweather_state_daily WHERE date=?",
        (DAY,),
    ).fetchone()
    assert official["reason"] == "blocked_attack_ranking_empty"
    assert official["state"] == "cash"

    preview = build_today_preview(
        conn,
        PreviewRequest.from_payloads(
            DAY,
            market={"trade_date": DAY, "live": False},
            attack_payload=_empty_payload(),
            defense_payload=_empty_payload(),
        ),
    )

    assert preview.status == "blocked"
    assert preview.date == DAY
    assert preview.state == official["state"]
    assert preview.reason == official["reason"]
    assert bool(preview.is_rebalance) == bool(official["is_rebalance"])
    assert preview.data_status == official["data_status"]
    assert preview.data_note == official["data_note"]
    assert preview.macro_source == "settled"
    assert preview.ranking_source == "settled"
    assert preview.engine_rule_version == ALLWEATHER_RULE_VERSION
    conn.close()


def test_preview_without_ranking_payload_still_reports_missing() -> None:
    conn = _empty_conn()
    preview = build_today_preview(
        conn,
        PreviewRequest.from_payloads(
            DAY,
            market={"trade_date": DAY, "live": False},
        ),
    )
    assert preview.reason == "blocked_attack_ranking_missing"
    assert preview.data_status == "blocked"
    conn.close()


def test_preview_quotes_cover_attack_ranks_beyond_top15() -> None:
    conn = _empty_conn()
    codes = [f"51{index:04d}" for index in range(1, 21)]
    with conn:
        conn.executemany(
            "INSERT INTO etf_daily (date, code, close, raw_close) VALUES (?, ?, ?, ?)",
            [(DAY, code, 1.0 + index, 1.0 + index) for index, code in enumerate(codes)],
        )
    repository = FactsRepository(conn)
    attack = AttackDay(
        DAY,
        "ok",
        tuple(AttackRank(code, rank) for rank, code in enumerate(codes, 1)),
        DAY,
    )
    quotes = _quotes(
        repository,
        DAY,
        initial_state(),
        attack,
        DefenseDay(DAY, "empty"),
        fetch_live=False,
    )
    assert codes[-1] in quotes
    assert quotes[codes[-1]].close == 20.0
    conn.close()


def test_preview_macro_carry_ignores_future_rows() -> None:
    conn = _empty_conn()
    with conn:
        conn.execute(
            "INSERT INTO fact_macro_daily "
            "(signal_date, hs300_close, hs300_ma250, hs300_below_ma250, breadth60, "
            " breadth_threshold, risk_condition, generated_at) "
            "VALUES ('2015-01-06', 4100, 3000, 0, 1.0, 0.3, 0, '2015-01-06 18:30:00')"
        )
    macro, source = _macro_for_snapshot(
        conn,
        "2015-01-04",
        PreviewMarketInput(),
        FactsRepository(conn),
    )
    assert macro is None
    assert source == "missing"
    conn.close()
