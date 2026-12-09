"""Phase 1: L2 实体/repository 契约。"""
from __future__ import annotations

import pytest

from domains.contracts import BREADTH_THRESHOLD, CORR_CAP, EQUITY_WEIGHT, STRATEGIES
from domains.entities import StrategyId, StrategyStateKind, TradeSide
from domains.facts import store as analytics_repo
from domains.shared.db import get_conn


def test_strategy_contracts_are_single_source_of_truth() -> None:
    assert set(STRATEGIES) == {StrategyId.CORE, StrategyId.GATED, StrategyId.DEFENSE}
    assert STRATEGIES[StrategyId.DEFENSE].top_n == 3
    assert BREADTH_THRESHOLD == 0.30
    assert CORR_CAP == 0.80
    assert EQUITY_WEIGHT == 0.40
    assert StrategyStateKind.CASH.value == "cash"
    assert TradeSide.SELL.value == "sell"


def test_macro_repository_upsert_and_list() -> None:
    conn = get_conn()
    analytics_repo.ensure_schema(conn)
    rows = [
        {
            "signal_date": "2026-11-19",
            "hs300_close": 3954.57,
            "hs300_ma250": 4605.41,
            "hs300_below_ma250": True,
            "breadth60": 0.1068,
            "breadth_threshold": 0.30,
            "risk_condition": True,
        }
    ]
    assert analytics_repo.replace_macro(conn, rows) == 1
    got = analytics_repo.get_macro(conn, "2026-11-19")
    assert got is not None
    assert got["hs300_below_ma250"] == 1
    assert got["risk_condition"] == 1
    assert analytics_repo.list_macro(conn, "2026-11-19", "2026-11-19")[0]["breadth60"] == pytest.approx(0.1068)


def test_core_and_defense_snapshot_are_idempotent() -> None:
    conn = get_conn()
    analytics_repo.ensure_schema(conn)
    analytics_repo.replace_core(
        conn,
        "2026-11-19",
        [{"code": "510300", "rank": 1, "score": 0.66, "factors": {"momentum": 1.0}, "reason": {"flags": []}}],
    )
    analytics_repo.replace_core(conn, "2026-11-19", [{"code": "510300", "rank": 1, "score": 0.70}])
    core = analytics_repo.list_core(conn, "2026-11-19")
    assert len(core) == 1
    assert core[0]["score"] == pytest.approx(0.70)
    assert core[0]["source"] == "legacy"

    defense = [
        {
            "code": "515300", "down_capture": -0.51, "down_excess": 0.012, "beta60": -0.37,
            "vol60": 0.119, "dd120": -0.02, "amount_yi": 1.1, "hard_floor_pass": True,
            "defense_score": 0.79, "corr_max": 0.0, "selected": True, "selection_status": "入选",
        }
    ]
    analytics_repo.replace_defense(conn, "2026-11-19", defense)
    analytics_repo.replace_defense(conn, "2026-11-19", defense)
    got = analytics_repo.list_defense(conn, "2026-11-19")
    assert len(got) == 1
    assert got[0]["selected"] == 1
    assert got[0]["selection_status"] == "入选"
