"""未复权收盘：AUM/成交额用 raw_close，收益/MA 仍用 qfq close。"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

import pytest

from domains.macro import snapshot as macro_snapshot
from domains.marketdata.repositories import daily as daily_repo
from domains.scoring import features
from domains.scoring.descriptors import profile
from domains.shared.db import get_conn
from tests.daily_seed import weekdays


def _bars(n: int = 70) -> tuple[list[dict], str]:
    day = date(2024, 1, 2)
    bars: list[dict] = []
    while len(bars) < n:
        if day.weekday() < 5:
            bars.append({"date": day.isoformat(), "close": 1.0, "raw_close": 2.0, "volume": 1_000_000.0})
        day += timedelta(days=1)
    return bars, bars[-1]["date"]


def test_profile_amount_uses_raw_close() -> None:
    bars, _ = _bars(25)
    result = profile.build(bars, [], 0.0)
    # 1e6 手 × 100 份/手 × 2.0 元 / 1e8 = 2.0 亿
    assert result["amount_yi"] == 2.0
    assert result["amount_yi_5d"] == 2.0


def test_features_aum_uses_raw_close_and_falls_back_to_qfq() -> None:
    bars, signal = _bars()
    meta = {"510300": {"name": "测试ETF", "fund_type": features.DOMESTIC_EQUITY}}
    shares = {"510300": [{"date": signal, "shares_yi": 10.0}]}
    rows = features.build_features(signal, meta, {"510300": bars}, shares)
    assert rows[0]["aum_yi"] == 20.0
    assert rows[0]["amount_yi"] == 2.0

    # 尚未回填 raw_close 的旧行退回 qfq close，至少保持旧行为可用。
    legacy = [{**bar, "raw_close": None} for bar in bars]
    rows = features.build_features(signal, meta, {"510300": legacy}, shares)
    assert rows[0]["aum_yi"] == 10.0
    assert rows[0]["amount_yi"] == 1.0


def test_features_raw_aum_uses_raw_shares_after_split() -> None:
    """raw_close 是未复权价，必须配 shares_raw；折算后的 shares_yi 只服务 qfq 口径。"""
    bars, signal = _bars()
    meta = {"510300": {"name": "测试ETF", "fund_type": features.DOMESTIC_EQUITY}}
    shares = {
        "510300": [
            {
                "date": signal,
                "shares_yi": 20.0,  # 折算后口径
                "shares_raw": 10.0,  # 未复权口径
            }
        ]
    }
    rows = features.build_features(signal, meta, {"510300": bars}, shares)
    assert rows[0]["aum_yi"] == 20.0


def test_macro_snapshot_amount_uses_raw_close_and_hand_multiplier() -> None:
    conn = get_conn()
    days = weekdays(65)
    with conn:
        conn.execute("INSERT INTO etfs (code, name, fund_type) VALUES ('510300', '沪深300ETF测试', '指数型-股票')")
        for day in days:
            conn.execute(
                "INSERT INTO etf_daily (date, code, close, raw_close, volume) VALUES (?, '510300', 1.0, 2.0, 1000000)",
                (day,),
            )
        conn.execute("INSERT INTO etf_shares (date, code, shares_yi) VALUES (?, '510300', 10.0)", (days[-1],))

    snapshot = macro_snapshot.build_snapshot(conn, days[-1], {})
    row = next(item for item in snapshot["etfs"] if item["code"] == "510300")
    # 1e6 手 × 100 份/手 × 2.0 元 / 1e8 = 2.0 亿；规模 10 亿份 × 2.0 元 = 20 亿。
    assert row["amount_yi"] == 2.0
    assert row["aum_yi"] == 20.0


def test_import_raw_closes_only_updates_raw_column(tmp_path) -> None:
    conn = get_conn()
    with conn:
        conn.execute("INSERT INTO etf_daily (date, code, close, volume) VALUES ('2024-01-02', '510300', 1.0, 100)")

    source = tmp_path / "raw.sqlite"
    src = sqlite3.connect(source)
    src.execute("CREATE TABLE raw_close (code TEXT, date TEXT, raw_close REAL, PRIMARY KEY (code, date))")
    src.execute("INSERT INTO raw_close VALUES ('510300', '2024-01-02', 2.0)")
    src.commit()
    src.close()

    result = daily_repo.import_raw_closes(str(source))
    row = conn.execute(
        "SELECT close, raw_close FROM etf_daily WHERE code='510300' AND date='2024-01-02'"
    ).fetchone()
    assert tuple(row) == (1.0, 2.0)  # qfq close 不变，只补 raw_close
    assert result == {"source": 1, "before": 0, "after": 1}

    empty = tmp_path / "empty.sqlite"
    sqlite3.connect(empty).close()
    with pytest.raises(ValueError):
        daily_repo.import_raw_closes(str(empty))
