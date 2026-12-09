"""宏观总览 API：沪深300/MA250、breadth60 与 MA60 上方 ETF 清单。"""

from __future__ import annotations

import sqlite3

import pytest

from domains.shared.db import get_conn
from pages.macro import router
from pipelines.build import macro_facts as analytics_backfill
from tests.daily_seed import weekdays


def _seed(conn: sqlite3.Connection) -> list[str]:
    days = weekdays(70)
    with conn:
        conn.executemany(
            "INSERT INTO etfs (code, name, fund_type) VALUES (?, ?, '指数型-股票')",
            [
                ("510300", "沪深300ETF测试"),
                ("510500", "中证500ETF测试"),
                ("512000", "红利ETF测试"),
            ],
        )
        conn.executemany("INSERT INTO trade_calendar (date) VALUES (?)", [(d,) for d in days])
        for i, day in enumerate(days):
            conn.execute(
                "INSERT INTO etf_daily (date, code, close, volume) VALUES (?, '510300', ?, ?)",
                (day, 100 * (1.001**i), 1_000_000),
            )
            conn.execute(
                "INSERT INTO etf_daily (date, code, close, volume) VALUES (?, '510500', ?, ?)",
                (day, 100 * (0.999**i), 1_000_000),
            )
            conn.execute(
                "INSERT INTO etf_daily (date, code, close, volume) VALUES (?, '512000', 100, 1000000)",
                (day,),
            )
            conn.execute(
                "INSERT INTO index_daily (date, code, open, high, low, close, volume) "
                "VALUES (?, '000300', ?, ?, ?, ?, 1)",
                (day, 4000 + i, 4010 + i, 3990 + i, 4000 + i),
            )
            conn.execute(
                "INSERT INTO fact_macro_daily "
                "(signal_date, hs300_close, hs300_ma250, hs300_below_ma250, breadth60, "
                "breadth_threshold, risk_condition) VALUES (?, ?, 4100, 1, 0.3333, 0.3, 1)",
                (day, 4000 + i),
            )
    return days


def test_macro_overview_exposes_kline_breadth_and_above_water_list() -> None:
    conn = get_conn()
    days = _seed(conn)

    data = router.overview()

    assert data["as_of"] == days[-1]
    assert len(data["history"]) == len(days)
    assert data["history"][-1]["close"] == 4069
    assert data["history"][-1]["ma250"] == 4100
    assert data["history"][-1]["breadth60"] == 0.3333
    assert data["breadth"]["valid"] == 3
    assert data["breadth"]["above"] == 1
    assert data["breadth"]["below"] == 2
    assert data["breadth"]["value"] == 0.3333
    assert data["breadth"]["computed_value"] == pytest.approx(1 / 3)
    assert data["breadth"]["ret1_valid"] == 3
    assert data["breadth"]["ret1_up"] == 1
    assert data["breadth"]["ret1_down"] == 1
    assert data["breadth"]["ret1_flat"] == 1
    assert data["breadth"]["ret1_up_ratio"] == pytest.approx(1 / 3)
    assert data["breadth"]["ret1_down_ratio"] == pytest.approx(1 / 3)
    assert data["breadth"]["ret1_flat_ratio"] == pytest.approx(1 / 3)
    assert data["breadth"]["median_ret1"] == pytest.approx(0.0)

    above = [row["code"] for row in data["breadth"]["etfs"] if row["above"]]
    assert above == ["510300"]
    rows = {row["code"]: row for row in data["breadth"]["etfs"]}
    assert rows["510300"]["ma60"] < rows["510300"]["close"]
    assert rows["510500"]["ma60"] > rows["510500"]["close"]
    assert rows["510300"]["theme"] == "沪深300"
    assert all("name" in row and "deviation" in row for row in data["breadth"]["etfs"])
    assert data["breadth"]["themes"]
    assert "strategies" not in data and "holdings" not in data


def test_rebuild_macro_exposes_daily_up_down_ratios_in_history() -> None:
    conn = get_conn()
    days = _seed(conn)
    analytics_backfill.rebuild_macro(conn, start=days[0], end=days[-1])
    router._CACHE.clear()

    data = router.overview()
    last = data["history"][-1]

    assert last["date"] == days[-1]
    assert last["ret1_valid"] == 3
    assert last["ret1_up"] == 1
    assert last["ret1_down"] == 1
    assert last["ret1_flat"] == 1
    assert last["ret1_up_ratio"] == pytest.approx(1 / 3)
    assert last["ret1_down_ratio"] == pytest.approx(1 / 3)
    assert last["ret1_flat_ratio"] == pytest.approx(1 / 3)
    assert last["median_ret1"] == pytest.approx(0.0)
    assert data["breadth"]["ret1_up"] == 1
    assert data["breadth"]["ret1_down"] == 1


def test_live_summary_omits_points(monkeypatch: pytest.MonkeyPatch) -> None:
    """今日页温度只需当前汇总；轻量接口不能带今日 points。"""
    monkeypatch.setattr(
        router.macro_intraday,
        "snapshot",
        lambda conn: {"trade_date": "2026-11-26", "up": 1, "down": 2, "flat": 0, "points": [{"time": "09:30"}]},
    )

    data = router.live_summary()

    assert data["up"] == 1
    assert "points" not in data


def test_provisional_row_merges_intraday_points_without_writing_facts() -> None:
    history = [
        {"date": f"2025-01-{i:02d}", "close": 4000.0, "ma250": 4000.0}
        for i in range(1, 2)
    ] * 249
    # 上面的日期会重复；这里只需要最近 249 个 close，日期不参与计算。
    history = [{"date": f"2025-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}", "close": 4000.0} for i in range(249)]
    live = {
        "trade_date": "2026-12-05",
        "points": [
            {"hs300_price": 4010.0},
            {"hs300_price": 4030.0},
            {"hs300_price": 3990.0},
        ],
        "hs300": {"price": 3990.0},
        "breadth60": 0.28,
        "threshold": 0.30,
        "valid": 10,
        "up": 4,
        "down": 5,
        "flat": 1,
        "median_pct": -0.001,
    }

    row = router._provisional_row(history, live)

    assert row is not None
    assert row["intraday"] is True
    assert row["open"] == 4010.0
    assert row["high"] == 4030.0
    assert row["low"] == 3990.0
    assert row["close"] == 3990.0
    assert row["ma250"] == pytest.approx((249 * 4000 + 3990) / 250, abs=0.001)
    assert row["breadth60"] == 0.28
    assert row["risk"] is True
    assert row["ret1_valid"] == 10
    assert row["ret1_up_ratio"] == 0.4
    assert row["ret1_down_ratio"] == 0.5
    assert row["ret1_flat_ratio"] == 0.1
    assert router._provisional_row(history, {**live, "points": []}) is None


def test_incremental_macro_matches_full_and_preserves_earlier_rows() -> None:
    conn = get_conn()
    days = _seed(conn)
    analytics_backfill.rebuild_macro(conn, start=days[0], end=days[-1])
    full = {
        row["signal_date"]: dict(row)
        for row in conn.execute("SELECT * FROM fact_macro_daily WHERE signal_date BETWEEN ? AND ?", (days[0], days[-1]))
    }
    start = days[60]
    with conn:
        conn.execute("DELETE FROM fact_macro_daily WHERE signal_date >= ?", (start,))

    result = analytics_backfill.rebuild_macro(conn, start=start, end=days[-1])

    assert result["start"] == start
    increment = {
        row["signal_date"]: dict(row)
        for row in conn.execute("SELECT * FROM fact_macro_daily WHERE signal_date >= ?", (start,))
    }
    assert set(increment) == {day for day in days if day >= start}
    for day, row in increment.items():
        keys = (
            "hs300_close", "hs300_ma250", "breadth60", "risk_condition",
            "ret1_valid", "ret1_up", "ret1_down", "ret1_flat", "median_ret1",
        )
        for key in keys:
            assert row[key] == full[day][key], (day, key)
    assert conn.execute("SELECT COUNT(*) FROM fact_macro_daily WHERE signal_date < ?", (start,)).fetchone()[0] >= 1


def test_macro_excludes_etf_without_current_bar() -> None:
    """停牌/退市标的不能用 ffill 的陈旧收盘进入 breadth 分母或涨跌家数。"""
    conn = get_conn()
    days = _seed(conn)
    with conn:
        conn.execute(
            "INSERT INTO etfs (code, name, fund_type) VALUES ('513999', '退市测试ETF', '指数型-股票')"
        )
        conn.executemany(
            "INSERT INTO etf_daily (date, code, close, volume) VALUES (?, '513999', 100, 1000000)",
            [(day,) for day in days[:65]],
        )

    analytics_backfill.rebuild_macro(conn, start=days[0], end=days[-1])
    row = conn.execute(
        "SELECT breadth60, ret1_valid, ret1_flat FROM fact_macro_daily WHERE signal_date=?",
        (days[-1],),
    ).fetchone()

    assert row["ret1_valid"] == 3
    assert row["ret1_flat"] == 1
    assert row["breadth60"] == pytest.approx(1 / 3, abs=1e-4)


def test_rebuild_macro_skips_day_without_index_close() -> None:
    """指数收盘未发布时不能写 risk=false：缺数据不等于风险解除。"""
    conn = get_conn()
    days = _seed(conn)
    with conn:
        conn.execute("DELETE FROM index_daily WHERE date=?", (days[-1],))
        conn.execute(
            "UPDATE fact_macro_daily SET hs300_close=NULL, hs300_ma250=NULL, "
            "hs300_below_ma250=0, risk_condition=0 WHERE signal_date=?",
            (days[-1],),
        )

    analytics_backfill.rebuild_macro(conn, start=days[0], end=days[-1])

    rows = {str(row["signal_date"])[:10]: dict(row) for row in conn.execute("SELECT * FROM fact_macro_daily")}
    assert days[-1] not in rows
    assert rows[days[-2]]["hs300_close"] is not None
