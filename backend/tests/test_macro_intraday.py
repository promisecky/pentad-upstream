from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from domains.facts import store as analytics_repo
from domains.macro import intraday as macro_intraday
from domains.macro import snapshot as macro_snapshot
from domains.shared.db import get_conn
from pages.macro import router

SHANGHAI = ZoneInfo("Asia/Shanghai")


def _at(hour: int, minute: int) -> datetime:
    return datetime(2026, 11, 23, hour, minute, tzinfo=SHANGHAI)


@pytest.fixture(autouse=True)
def _reset_intraday_cache():
    macro_intraday._last = None
    yield
    macro_intraday._last = None


def _seed_thresholds(conn) -> None:
    conn.execute("INSERT INTO trade_calendar (date) VALUES (?)", ("2026-11-23",))
    rows = [
        ("2026-11-20", "510300", "沪深300ETF", "沪深300", "宽基", 10.0, 10.0),
        ("2026-11-20", "159915", "创业板ETF", "创业板", "创业板", 20.0, 20.0),
    ]
    conn.executemany(
        "INSERT INTO fact_macro_breadth "
        "(signal_date, code, name, theme, group_name, close, ma60, ma59, deviation, above) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 1)",
        [(day, code, name, theme, group, close, close, ma59) for day, code, name, theme, group, close, ma59 in rows],
    )
    conn.commit()


def test_compute_live_breadth_and_persist(monkeypatch) -> None:
    conn = get_conn()
    _seed_thresholds(conn)
    quotes = {
        "510300": {"price": 11.0, "time": "2026-11-23 13:04:59", "pct": 0.01},
        "159915": {"price": 19.0, "time": "2026-11-23 13:04:59", "pct": -0.02},
        "000300": {"price": 4000.0, "time": "2026-11-23 13:04:59", "pct": -0.003},
    }

    def fake_fetch(codes, timeout=None):
        assert timeout == 8.0
        assert "000300" in codes
        return quotes

    monkeypatch.setattr(macro_intraday.realtime, "fetch_quotes", fake_fetch)
    state = macro_intraday.compute(conn, now=_at(13, 5), force=True)

    assert state["trade_date"] == "2026-11-23"
    assert state["as_of"] == "2026-11-20"
    assert state["live"] is True
    assert (state["above"], state["below"], state["valid"]) == (1, 1, 2)
    assert state["breadth60"] == 0.5
    assert (state["up"], state["down"], state["flat"]) == (1, 1, 0)
    assert state["median_pct"] == -0.005
    assert state["hs300"] == {"price": 4000.0, "pct": -0.003}
    points = analytics_repo.list_macro_intraday(conn, "2026-11-23")
    assert len(points) == 1
    assert points[0]["ts"] == "2026-11-23 13:04:59"
    assert points[0]["breadth60"] == 0.5


def test_stale_quotes_do_not_create_live_point(monkeypatch) -> None:
    conn = get_conn()
    _seed_thresholds(conn)
    stale = {"510300": {"price": 11.0, "time": "2026-11-20 15:00:00", "pct": 0.01}}
    monkeypatch.setattr(macro_intraday.realtime, "fetch_quotes", lambda codes, timeout=None: stale)
    state = macro_intraday.compute(conn, now=_at(13, 5), force=True)

    assert state["live"] is False
    assert state["breadth60"] is None
    assert analytics_repo.list_macro_intraday(conn, "2026-11-23") == []


def test_snapshot_returns_last_point_outside_sampling_window(monkeypatch) -> None:
    conn = get_conn()
    _seed_thresholds(conn)
    quotes = {
        "510300": {"price": 11.0, "time": "2026-11-23 13:04:59", "pct": 0.01},
        "159915": {"price": 19.0, "time": "2026-11-23 13:04:59", "pct": -0.02},
    }
    monkeypatch.setattr(macro_intraday.realtime, "fetch_quotes", lambda codes, timeout=None: quotes)
    macro_intraday.compute(conn, now=_at(13, 5), force=True)

    state = macro_intraday.snapshot(conn, now=_at(12, 0), force=True)
    assert state["live"] is False
    assert state["is_trading"] is False
    assert state["breadth60"] == 0.5
    assert len(state["points"]) == 1


def test_live_endpoint_delegates_to_service(monkeypatch) -> None:
    monkeypatch.setattr(router.macro_intraday, "snapshot", lambda conn: {"trade_date": "2026-11-23"})
    assert router.live() == {"trade_date": "2026-11-23", "provisional": None}


def test_materialize_then_load_snapshot() -> None:
    conn = get_conn()
    conn.execute("INSERT INTO etfs (code, name, fund_type) VALUES (?, ?, ?)", ("510300", "沪深300ETF", "指数型-股票"))
    dates = pd.bdate_range("2025-01-01", periods=60).strftime("%Y-%m-%d")
    conn.executemany(
        "INSERT INTO etf_daily (date, code, close, volume) VALUES (?, ?, ?, 1000)",
        [(day, "510300", float(index + 1)) for index, day in enumerate(dates)],
    )
    conn.commit()
    signal_date = dates[-1]
    macro = {"signal_date": signal_date, "breadth60": 1.0, "breadth_threshold": 0.3}

    written = macro_snapshot.materialize(conn, signal_date, macro, force=True)
    assert written == 1
    loaded = macro_snapshot.load_snapshot(conn, signal_date, macro)

    assert loaded is not None
    assert loaded["valid"] == 1
    assert loaded["above"] == 1
    assert loaded["computed_value"] == 1.0
    row = loaded["etfs"][0]
    assert row["ma59"] == 31.0
    assert row["above"] is True


def test_snapshot_falls_back_to_previous_day_before_0915(monkeypatch) -> None:
    conn = get_conn()
    _seed_thresholds(conn)
    with conn:
        conn.execute("INSERT INTO trade_calendar (date) VALUES ('2026-11-24')")
    quotes = {
        "510300": {"price": 11.0, "time": "2026-11-23 13:04:59", "pct": 0.01},
        "159915": {"price": 19.0, "time": "2026-11-23 13:04:59", "pct": -0.02},
    }
    monkeypatch.setattr(macro_intraday.realtime, "fetch_quotes", lambda codes, timeout=None: quotes)
    macro_intraday.compute(conn, now=_at(13, 5), force=True)

    state = macro_intraday.snapshot(conn, now=datetime(2026, 11, 24, 8, 0, tzinfo=SHANGHAI))

    assert state["is_previous"] is True
    assert state["trade_date"] == "2026-11-23"
    assert state["live"] is False
    assert state["breadth60"] == 0.5
    assert len(state["points"]) == 1
    assert state["points"][0]["ts"].startswith("2026-11-23")


def test_snapshot_does_not_fall_back_after_0915(monkeypatch) -> None:
    conn = get_conn()
    _seed_thresholds(conn)
    with conn:
        conn.execute("INSERT INTO trade_calendar (date) VALUES ('2026-11-24')")
    monkeypatch.setattr(macro_intraday.realtime, "fetch_quotes", lambda codes, timeout=None: {})

    state = macro_intraday.snapshot(conn, now=datetime(2026, 11, 24, 9, 16, tzinfo=SHANGHAI))

    assert state["is_previous"] is False
    assert state["points"] == []


def test_snapshot_reports_sampling_clock(monkeypatch) -> None:
    conn = get_conn()
    _seed_thresholds(conn)
    quotes = {
        "510300": {"price": 11.0, "time": "2026-11-23 13:04:59", "pct": 0.01},
        "159915": {"price": 19.0, "time": "2026-11-23 13:04:59", "pct": -0.02},
        "000300": {"price": 4000.0, "time": "2026-11-23 13:04:59", "pct": -0.003},
    }
    monkeypatch.setattr(macro_intraday.realtime, "fetch_quotes", lambda codes, timeout=None: quotes)

    state = macro_intraday.snapshot(conn, now=_at(13, 5), force=True)

    expected_now = int(_at(13, 5).timestamp() * 1000)
    assert state["server_now_ms"] == expected_now
    assert state["sample_interval_sec"] == 15
    assert state["is_trading_day"] is True
    assert state["sampling_active"] is True
    assert state["last_sample_at_ms"] == expected_now
    assert state["next_sample_at_ms"] == expected_now + 15_000


def test_snapshot_lunch_points_to_next_window(monkeypatch) -> None:
    conn = get_conn()
    _seed_thresholds(conn)
    quotes = {
        "510300": {"price": 11.0, "time": "2026-11-23 11:29:00", "pct": 0.01},
        "159915": {"price": 19.0, "time": "2026-11-23 11:29:00", "pct": -0.02},
    }
    monkeypatch.setattr(macro_intraday.realtime, "fetch_quotes", lambda codes, timeout=None: quotes)
    macro_intraday.compute(conn, now=_at(11, 29), force=True)

    state = macro_intraday.snapshot(conn, now=_at(12, 0))

    assert state["sampling_active"] is False
    assert state["next_sample_at_ms"] == int(
        datetime(2026, 11, 23, 13, 0, tzinfo=SHANGHAI).timestamp() * 1000
    )


def test_snapshot_pre_open_points_to_0915() -> None:
    conn = get_conn()
    _seed_thresholds(conn)
    state = macro_intraday.snapshot(conn, now=_at(8, 0))

    assert state["sampling_active"] is False
    assert state["next_sample_at_ms"] == int(
        datetime(2026, 11, 23, 9, 15, tzinfo=SHANGHAI).timestamp() * 1000
    )


def test_snapshot_after_1505_ends_sampling() -> None:
    conn = get_conn()
    _seed_thresholds(conn)
    state = macro_intraday.snapshot(conn, now=datetime(2026, 11, 23, 15, 6, tzinfo=SHANGHAI))

    assert state["sampling_active"] is False
    assert state["next_sample_at_ms"] is None


def test_snapshot_non_trading_day_has_no_next_sample() -> None:
    conn = get_conn()
    _seed_thresholds(conn)
    state = macro_intraday.snapshot(conn, now=datetime(2026, 11, 24, 10, 0, tzinfo=SHANGHAI))

    assert state["is_trading_day"] is False
    assert state["sampling_active"] is False
    assert state["next_sample_at_ms"] is None
