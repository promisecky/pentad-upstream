"""API 读模型缓存：命中、失效、清空不影响事实。"""

from __future__ import annotations

from data.store.database import get_conn
from pages.strategy import router
from services import read_model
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
    monkeypatch.setattr(router.realtime, "is_trading_time", lambda: False)
    first = router.overview()
    assert first["as_of"] == "2026-11-20"

    def boom(conn):  # noqa: ANN001 - 故意让 cache miss 暴露
        raise AssertionError("overview should hit api_read_model")

    monkeypatch.setattr(router, "_overview_payload", boom)
    second = router.overview()
    assert second["as_of"] == first["as_of"]
    assert second["strategies"]["core"]["state"] == first["strategies"]["core"]["state"]
    # 缓存命中仍会按当前防御缓存补摘要；这里没有缓存，保持 None。
    assert second["defense_preview"] is None


def test_overview_revision_is_bumped_by_compute_layer() -> None:
    conn = get_conn()
    before = read_model.overview_revision(conn)
    read_model.bump_overview(conn)
    after = read_model.overview_revision(conn)
    assert before != after
    assert after != "0"


def test_overview_trading_path_is_not_cached(monkeypatch) -> None:
    monkeypatch.setattr(router.realtime, "is_trading_time", lambda: True)
    monkeypatch.setattr(router, "_overview_payload", lambda conn: {"as_of": "live"})
    assert router.overview()["as_of"] == "live"

    conn = get_conn()
    assert read_model.get(conn, read_model.OVERVIEW_KEY, read_model.overview_revision(conn)) is None


def test_overview_cache_invalidated_after_revision_bump(monkeypatch) -> None:
    _seed_live_overview()
    monkeypatch.setattr(router.realtime, "is_trading_time", lambda: False)
    router.overview()

    conn = get_conn()
    read_model.bump_overview(conn)
    calls: list[int] = []
    monkeypatch.setattr(router, "_overview_payload", lambda conn: calls.append(1) or {"as_of": "rebuilt"})
    assert router.overview()["as_of"] == "rebuilt"
    assert calls == [1]
