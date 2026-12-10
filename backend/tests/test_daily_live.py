"""盘中预选: 实时现价合成今日 bar 的字段口径与时点守卫(纯函数, 不触网)。"""

from __future__ import annotations

import json
import threading
import time
import zlib

import pytest

from domains.scoring.core import store as core_store
from domains.shared.db import get_conn
from pages.strategy.today.live import context, preview
from pages.strategy.today.screen import store as screen_store


def test_synthetic_bar_uses_quote_fields() -> None:
    quote = {"price": 4.03, "open": 4.039, "high": 4.044, "low": 4.018, "volume": 4_241_375.0}

    bar = context.synthetic_bar("2026-11-17", quote)

    assert bar == {
        "date": "2026-11-17",
        "open": 4.039,
        "close": 4.03,
        "high": 4.044,
        "low": 4.018,
        "volume": 4_241_375.0,
    }


def test_synthetic_bar_rejects_halted_quote() -> None:
    assert context.synthetic_bar("2026-11-17", {"price": 0, "volume": 0}) is None
    assert context.synthetic_bar("2026-11-17", {"price": None, "volume": 1.0}) is None


def test_ranking_rows_attach_node_close_and_prev_rank() -> None:
    """全量实时排名要带节点收盘价和昨日排名，否则「节点涨跌 / 排名变化」全是空。"""
    conn = get_conn()
    core_store.ensure_schema(conn)
    screen_store.ensure_schema(conn)
    with conn:
        conn.execute("INSERT INTO etf_daily (date, code, close) VALUES ('2026-11-19', '512800', 1.0)")
        conn.execute(
            "INSERT INTO fitted_core_pick "
            "(signal_date, code, name, core_rank, core_score, held, action) "
            "VALUES ('2026-11-19', '512800', '银行ETF', 2, 0.6, 1, 'hold')"
        )
        conn.executemany(
            "INSERT OR REPLACE INTO trade_calendar (date) VALUES (?)",
            [("2026-11-18",), ("2026-11-19",)],
        )
        payload = zlib.compress(
            json.dumps({"rows": [{"code": "512800", "attack_rank": 2}]}).encode("utf-8")
        )
        conn.execute(
            "INSERT OR REPLACE INTO fitted_daily_screen "
            "(signal_date, day_generated_at, node_generated_at, min_aum_yi, generated_at, payload) "
            "VALUES ('2026-11-18', NULL, NULL, 2.0, '2026-11-18 20:00:00', ?)",
            (payload,),
        )
    built = [{"code": "512800"}, {"code": "512900"}]

    preview._attach_node_marks(conn, built, "2026-11-19")
    assert preview._attach_prev_ranks(conn, built, "2026-11-19") is True

    assert built[0]["node_close"] == 1.0
    assert built[0]["prev_rank"] == 2
    assert built[1]["node_close"] is None
    assert built[1]["prev_rank"] is None


def test_async_live_refresh_returns_running_then_done(monkeypatch: pytest.MonkeyPatch) -> None:
    """手动刷新不能阻塞请求：POST 立即返回 running，后台完成后状态可轮询。"""
    preview._REFRESH_STATE.update(  # noqa: SLF001
        state="idle",
        phase="idle",
        phase_index=0,
        started_at=None,
        started_at_ms=None,
        finished_at=None,
        finished_at_ms=None,
        refreshed_at=None,
        ranking_rows=0,
        error=None,
    )

    def fake_refresh(conn, day=None, on_phase=None):
        if on_phase:
            on_phase(0, "picks")
            on_phase(1, "ranking")
        return {"refreshed_at": "2026-11-26 19:00:00", "ranking_rows": 3, "picks": {}}

    monkeypatch.setattr(preview, "refresh", fake_refresh)

    started = preview.refresh_async()

    assert started["state"] == "running"
    assert started["phase"] == "starting"
    assert started["phase_total"] == 2
    assert started["started_at_ms"] and started["started_at_ms"] > 0
    for _ in range(100):
        if preview.refresh_status()["state"] != "running":
            break
        time.sleep(0.01)
    finished = preview.refresh_status()
    assert finished["state"] == "done"
    assert finished["phase"] == "done"
    assert finished["phase_index"] == 2
    assert finished["phase_total"] == 2
    assert finished["refreshed_at"] == "2026-11-26 19:00:00"
    assert finished["ranking_rows"] == 3
    assert finished["finished_at_ms"] >= finished["started_at_ms"]
    assert finished["elapsed_ms"] >= 0
    assert finished["server_now_ms"] >= finished["finished_at_ms"]


def test_cache_payload_has_fresh_clock_and_expiry(monkeypatch: pytest.MonkeyPatch) -> None:
    preview._ranking_cache.update(date=None, stamp=0.0, data=None)  # noqa: SLF001
    first = preview._store(preview._ranking_cache, "2026-11-26", {"live": True, "rows": []}, 600)  # noqa: SLF001
    assert first["ttl_sec"] == 600
    assert first["expires_at_ms"] == first["computed_at_ms"] + 600_000
    assert first["server_now_ms"] >= first["computed_at_ms"]

    monkeypatch.setattr(preview.time, "time", lambda: first["computed_at_ms"] / 1000 + 5)
    second = preview._cached(preview._ranking_cache, "2026-11-26", 600)  # noqa: SLF001
    assert second is not None
    assert second["computed_at_ms"] == first["computed_at_ms"]
    assert second["expires_at_ms"] == first["expires_at_ms"]
    assert second["server_now_ms"] == first["computed_at_ms"] + 5_000


def test_core_actions_split_hold_buy_sell() -> None:
    """今日页要直接看到持有/卖出/买入，调仓差必须在后端拆好。"""
    held = [
        {"code": "A", "name": "A", "core_rank": 1, "today_rank": 2},
        {"code": "B", "name": "B", "core_rank": 5, "today_rank": 20},
    ]
    target = ["A", "C"]
    scored = [
        {"code": "A", "name": "A", "core_rank": 1, "core_score": 0.9},
        {"code": "C", "name": "C", "core_rank": 2, "core_score": 0.8},
    ]

    actions = preview._core_actions(held, target, scored)  # noqa: SLF001

    assert [row["code"] for row in actions["hold"]] == ["A"]
    assert [row["code"] for row in actions["sell"]] == ["B"]
    assert [row["code"] for row in actions["buy"]] == ["C"]
    assert actions["hold"][0]["weight"] == 0.5
    assert actions["buy"][0]["weight"] == 0.5


def test_non_trading_day_still_returns_clock_and_last_day(monkeypatch: pytest.MonkeyPatch) -> None:
    """非交易日没有实时排名，但页面仍要知道当前时间、最近收盘日与交易状态。"""
    conn = get_conn()
    with conn:
        conn.execute("INSERT INTO trade_calendar (date) VALUES ('2026-11-20')")
    monkeypatch.setattr(preview.realtime, "is_trading_time", lambda: False)

    payload = preview._compute(conn, "2026-11-22", force=True)

    assert payload["live"] is False
    assert payload["reason"] == "今日非交易日"
    assert payload["last_day"] == "2026-11-20"
    assert payload["is_trading"] is False
    assert payload["server_now"] > 0


def test_compute_is_single_flight(monkeypatch: pytest.MonkeyPatch) -> None:
    """缓存过期时并发请求只能有一个线程做全市场预演, 其余等结果, 不能各算一遍。"""
    calls: list[str] = []
    started = threading.Event()
    release = threading.Event()

    monkeypatch.setattr(preview.features, "trading_days", lambda conn: ["2026-12-10"])

    def slow_load(conn: object, day: str, calendar: list[str]) -> None:
        calls.append(day)
        started.set()
        assert release.wait(timeout=5)
        return None

    monkeypatch.setattr(preview.context, "load_context", slow_load)
    preview._compute_cache.update(date=None, stamp=0.0, data=None)  # noqa: SLF001

    results: dict[int, dict[str, object]] = {}

    def run(index: int) -> None:
        results[index] = preview._compute(get_conn(), "2026-12-10")

    first = threading.Thread(target=run, args=(1,))
    first.start()
    assert started.wait(timeout=2)
    second = threading.Thread(target=run, args=(2,))
    second.start()
    time.sleep(0.1)  # 让第二个请求在第一个算完前进入 _compute
    release.set()
    first.join(timeout=3)
    second.join(timeout=3)

    assert calls == ["2026-12-10"]
    assert results[1]["reason"] == results[2]["reason"] == "无历史交易日"


def test_compute_rejects_incomplete_quote_set(monkeypatch: pytest.MonkeyPatch) -> None:
    """行情只回来一半时不能出目标: 否则没报价的持仓会被误判成卖出。"""
    monkeypatch.setattr(preview.features, "trading_days", lambda conn: ["2026-12-10"])
    monkeypatch.setattr(
        preview.context,
        "load_context",
        lambda conn, day, calendar: {
            "last_day": "2026-12-09",
            "meta": {},
            "daily_all": {"A": [], "B": []},
            "daily_dates": {},
            "shares_all": {},
            "shares_dates": {},
            "bench": [],
        },
    )
    monkeypatch.setattr(preview.context, "held_positions", lambda conn, day: (["A"], [{"code": "A"}]))
    monkeypatch.setattr(
        preview.realtime,
        "fetch_quotes",
        lambda codes, timeout=None: {"A": {"price": 1.0, "time": "2026-12-10 14:50:00"}},
    )
    preview._compute_cache.update(date=None, stamp=0.0, data=None)  # noqa: SLF001

    data = preview._compute(get_conn(), "2026-12-10")

    assert data["live"] is False
    assert data["incomplete"] is True
    assert "行情不完整" in data["reason"]


def test_ranking_payload_carries_plan_from_same_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    """排名行与下一节点预览必须来自同一个 _compute 快照, 不能拿 60 秒预演去拼。"""
    c = {
        "live": True,
        "as_of": "2026-12-10 14:50:00",
        "meta": {},
        "daily_all": {},
        "rows": [],
        "candidates": [{"code": "510300"}, {"code": "510500"}],
        "scored": [
            {"code": "510300", "name": "A", "core_rank": 1, "core_score": 0.9},
            {"code": "510500", "name": "B", "core_rank": 2, "core_score": 0.8},
            {"code": "512999", "name": "C", "core_rank": 99, "core_score": 0.1},
        ],
        "held_codes": ["512999"],
        "held": [{"code": "512999", "name": "C", "core_rank": 99, "core_score": 0.1, "action": "hold"}],
        "target": ["510300", "510500"],
        "on_rebalance": True,
        "defense_trigger": False,
        "next_rebalance": "2026-12-17",
        "last_node": "2026-12-03",
        "quotes": {},
    }
    monkeypatch.setattr(preview, "_compute", lambda conn, day, force=False: c)
    monkeypatch.setattr(preview.rows, "build_rows", lambda *args, **kwargs: [])
    monkeypatch.setattr(preview, "_attach_node_marks", lambda *args, **kwargs: None)
    preview._ranking_cache.update(date=None, stamp=0.0, data=None)  # noqa: SLF001

    data = preview.build_ranking(get_conn(), "2026-12-10")

    assert data["actions"]["mode"] == "rebalance"
    assert [item["code"] for item in data["actions"]["buy"]] == ["510300", "510500"]
    assert [item["code"] for item in data["actions"]["sell"]] == ["512999"]
    assert data["actions"]["hold"] == []
    assert data["target"] == ["510300", "510500"]
    assert data["held"][0]["today_rank"] == 99


def test_cache_ttl_follows_trading_hours(monkeypatch: pytest.MonkeyPatch) -> None:
    """收盘后行情不再变, 缓存要跨过 60 秒轮询, 否则每分钟重跑一次全市场评分。"""
    monkeypatch.setattr(preview.realtime, "is_trading_time", lambda: True)
    assert preview._ttl() == preview.LIVE_TTL_SEC

    monkeypatch.setattr(preview.realtime, "is_trading_time", lambda: False)
    assert preview._ttl() == preview.LIVE_IDLE_TTL_SEC


def test_quote_bar_requires_today_timestamp() -> None:
    """开盘前行情仍停在昨日收盘, 拼成今日 bar 会让今日与昨日重复。"""
    quote = {"price": 4.03, "volume": 1000.0, "time": "2026-11-17 10:43:52"}

    assert context.quote_bar(quote, "2026-11-17") is not None
    assert context.quote_bar({**quote, "time": "2026-11-14 15:00:00"}, "2026-11-17") is None
    assert context.quote_bar({**quote, "time": None}, "2026-11-17") is None


def test_fill_auction_volume_uses_previous_day() -> None:
    """09:25 前集合竞价没有成交量, 用上一交易日成交量占位, 否则整池被成交量校验剔除。"""
    bar = {"date": "2026-11-20", "close": 1.2, "volume": 0.0}
    history = [{"date": "2026-11-19", "volume": 1234.0}]

    filled = context.fill_auction_volume(bar, history)

    assert filled["volume"] == 1234.0
    assert filled["close"] == 1.2
    assert bar["volume"] == 0.0  # 不修改入参


def test_fill_auction_volume_keeps_real_volume() -> None:
    bar = {"date": "2026-11-20", "volume": 50.0}
    assert context.fill_auction_volume(bar, [{"volume": 999.0}])["volume"] == 50.0
