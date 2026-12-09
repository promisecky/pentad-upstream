"""API 读模型缓存：命中、失效、清空不影响事实。"""

from __future__ import annotations

from domains.shared import cache as read_model
from domains.shared.db import get_conn
from domains.strategy import store as strategy_store
from pages.architecture import router as architecture_router
from pages.strategy.backtest import router as backtest_router
from pages.strategy.today import router as today_router
from pages.strategy.trades import router as trades_router
from tests.test_strategy_api import _seed_live_overview


def test_read_model_roundtrip_and_revision() -> None:
    conn = get_conn()
    read_model.ensure_schema(conn)
    read_model.put(conn, "k", "r1", {"value": 1})
    assert read_model.get(conn, "k", "r1") == {"value": 1}
    assert read_model.get(conn, "k", "r2") is None
    read_model.clear(conn, "k")
    assert read_model.get(conn, "k", "r1") is None


def test_overview_cache_hits_outside_trading(monkeypatch) -> None:
    _seed_live_overview()
    monkeypatch.setattr(today_router.realtime, "is_trading_time", lambda: False)
    first = today_router.overview()
    assert first["as_of"] == "2026-11-20"

    def boom(conn, clock):  # noqa: ANN001 - 故意让 cache miss 暴露
        raise AssertionError("overview should hit api_read_model")

    monkeypatch.setattr(today_router, "_overview_payload", boom)
    second = today_router.overview()
    assert second["as_of"] == first["as_of"]
    assert second["strategies"]["core"]["state"] == first["strategies"]["core"]["state"]
    # 缓存命中仍会按当前防御缓存补摘要；这里没有缓存，保持 None。
    assert second["defense_preview"] is None


def test_overview_revision_is_bumped_by_compute_layer() -> None:
    conn = get_conn()
    before = read_model.overview_revision(conn)
    read_model.bump_read_models(conn)
    after = read_model.overview_revision(conn)
    assert before != after
    assert after != "0"


def test_bump_read_models_clears_cache_and_bumps_both() -> None:
    conn = get_conn()
    read_model.put(conn, "x", "old", {"a": 1})
    before_overview = read_model.overview_revision(conn)
    before_compare = read_model.compare_revision(conn)

    read_model.bump_read_models(conn)

    assert read_model.get(conn, "x", "old") is None
    assert read_model.overview_revision(conn) != before_overview
    assert read_model.compare_revision(conn) != before_compare


def test_overview_trading_path_is_not_cached(monkeypatch) -> None:
    monkeypatch.setattr(today_router.realtime, "is_trading_time", lambda: True)
    monkeypatch.setattr(today_router, "_overview_payload", lambda conn, clock: {"as_of": "live"})
    assert today_router.overview()["as_of"] == "live"

    conn = get_conn()
    assert read_model.get(conn, read_model.OVERVIEW_KEY, read_model.overview_revision(conn)) is None


def test_overview_cache_invalidated_after_revision_bump(monkeypatch) -> None:
    _seed_live_overview()
    monkeypatch.setattr(today_router.realtime, "is_trading_time", lambda: False)
    today_router.overview()

    conn = get_conn()
    read_model.bump_read_models(conn)
    calls: list[int] = []
    monkeypatch.setattr(today_router, "_overview_payload", lambda conn, clock: calls.append(1) or {"as_of": "rebuilt"})
    assert today_router.overview()["as_of"] == "rebuilt"
    assert calls == [1]


def _seed_compare() -> None:
    strategy_store.replace_nav(
        get_conn(),
        "core",
        [
            {"date": "2026-11-18", "nav": 1.0, "daily_return": 0.0, "drawdown": 0.0},
            {"date": "2026-11-19", "nav": 1.01, "daily_return": 0.01, "drawdown": 0.0},
        ],
    )


def test_compare_cache_hits_and_invalidates(monkeypatch) -> None:
    _seed_compare()
    first = backtest_router.compare(None, None)
    assert first["as_of"] == "2026-11-19"

    def boom(conn, start, end):  # noqa: ANN001 - 故意让 cache miss 暴露
        raise AssertionError("compare should hit api_read_model")

    monkeypatch.setattr(backtest_router, "_compare_payload", boom)
    second = backtest_router.compare(None, None)
    assert second["as_of"] == first["as_of"]
    assert second["dates"] == first["dates"]

    read_model.bump_read_models(get_conn())
    monkeypatch.setattr(
        backtest_router,
        "_compare_payload",
        lambda conn, start, end: {"as_of": "rebuilt", "dates": []},
    )
    assert backtest_router.compare(None, None)["as_of"] == "rebuilt"


def test_compare_cache_prunes_old_ranges() -> None:
    conn = get_conn()
    read_model.ensure_schema(conn)
    for index in range(read_model.CACHE_LIMIT + 2):
        read_model.put(
            conn,
            read_model.compare_key(f"2020-01-{index + 1:02d}", None),
            "r",
            {"index": index},
        )

    read_model.prune(conn, read_model.COMPARE_KEY_PREFIX, read_model.CACHE_LIMIT)

    count = conn.execute(
        "SELECT COUNT(*) FROM api_read_model WHERE key LIKE ?",
        (f"{read_model.COMPARE_KEY_PREFIX}%",),
    ).fetchone()[0]
    assert count == read_model.CACHE_LIMIT


def test_nodes_cache_hits(monkeypatch) -> None:
    _seed_live_overview()
    first = trades_router.nodes("core")
    assert first["strategy_id"] == "core"

    def boom(conn, sid, start, end):  # noqa: ANN001 - 故意让 cache miss 暴露
        raise AssertionError("nodes should hit api_read_model")

    monkeypatch.setattr(trades_router, "_nodes_payload", boom)
    second = trades_router.nodes("core")
    assert second["strategy_id"] == "core"
    assert len(second["nodes"]) == len(first["nodes"])


def test_ledger_cache_hits(monkeypatch) -> None:
    first = trades_router.ledger("core")
    assert first["strategy_id"] == "core"

    def boom(conn, sid, start, end):  # noqa: ANN001 - 故意让 cache miss 暴露
        raise AssertionError("ledger should hit api_read_model")

    monkeypatch.setattr(trades_router, "_ledger_payload", boom)
    second = trades_router.ledger("core")
    assert second["strategy_id"] == "core"
    assert second["days"] == first["days"]


def test_clear_read_model_prefix_keeps_facts() -> None:
    conn = get_conn()
    read_model.put(conn, read_model.compare_key(None, None), "r", {"kind": "compare"})
    read_model.put(conn, read_model.ledger_key("core", None, None), "r", {"kind": "ledger"})

    result = architecture_router.clear_read_model(prefix="strategies/compare")

    assert result["ok"] is True
    assert read_model.get(conn, read_model.compare_key(None, None), "r") is None
    assert read_model.get(conn, read_model.ledger_key("core", None, None), "r") == {"kind": "ledger"}


def test_overview_cache_excludes_dynamic_clock_fields(monkeypatch) -> None:
    """缓存只能存静态 payload；server_now/交易日/周期进度必须在响应边界注入。"""
    _seed_live_overview()
    monkeypatch.setattr(today_router, "_today", lambda: "2026-11-24")
    monkeypatch.setattr(today_router.realtime, "is_trading_time", lambda: False)
    monkeypatch.setattr(today_router.realtime, "fetch_quotes", lambda codes, timeout=None: {})

    payload = today_router.overview()
    assert payload["server_now_ms"] > 0

    conn = get_conn()
    revision = read_model.overview_revision(conn)
    cached = read_model.get(conn, read_model.OVERVIEW_KEY, revision)
    assert cached is not None
    for key in ("server_now_ms", "trading_day", "market_open", "node_cycle_day"):
        assert key not in cached
