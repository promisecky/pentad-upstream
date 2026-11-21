"""/api/strategies 的实体读取契约。"""
from __future__ import annotations

from data.store.database import get_conn
from pages.strategy import router
from services import strategy_store


def _seed() -> None:
    conn = get_conn()
    strategy_store.replace_ranking(
        conn, "core", "2026-11-19", "weekly",
        [{"rank": 1, "code": "510300", "score": 0.66, "source": "test"}],
    )
    strategy_store.replace_state(
        conn, [{"strategy_id": "core", "date": "2026-11-19", "state": "normal", "node_date": "2026-11-19"}]
    )
    strategy_store.replace_holdings(
        conn, "core", "2026-11-19",
        [{"effective_date": "2026-11-19", "code": "510300", "weight": 0.2, "entry_date": "2026-11-19"}],
    )
    strategy_store.replace_nav(
        conn, "core",
        [
            {"date": "2026-11-18", "nav": 1.0, "daily_return": 0.0, "drawdown": 0.0},
            {"date": "2026-11-19", "nav": 1.01, "daily_return": 0.01, "drawdown": 0.0},
        ],
    )


def test_strategy_api_reads_entities() -> None:
    _seed()
    state = router.state("core", "2026-11-19")
    assert state["state"] == "normal"
    hold = router.holdings("core", "2026-11-19")
    assert hold["holdings"][0]["code"] == "510300"
    nav = router.nav("core", "2026-11-18", "2026-11-19")
    assert nav["stats"]["cumulative"] == 0.01
    rank = router.ranking("core", "2026-11-19", "weekly")
    assert rank["rows"][0]["code"] == "510300"


def test_strategy_api_rejects_unknown_strategy() -> None:
    try:
        router.state("nope", "2026-11-19")
    except Exception as e:  # HTTPException
        assert getattr(e, "status_code", None) == 404
    else:
        raise AssertionError("unknown strategy must fail")
