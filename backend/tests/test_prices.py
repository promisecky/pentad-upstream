"""raw/AUM 价格选择: 窗口内 all-or-none, 不逐 bar 混用 qfq。"""

from __future__ import annotations

from domains.marketdata.prices import raw_last_price, raw_price_series


def _bar(close: float, raw: float | None) -> dict:
    return {"close": close, "raw_close": raw}


def test_raw_series_prefers_complete_raw_window() -> None:
    bars = [_bar(1.0, 2.0), _bar(1.1, 2.2), _bar(1.2, 2.4)]
    prices, basis = raw_price_series(bars, 3)
    assert basis == "raw"
    assert prices == [2.0, 2.2, 2.4]


def test_missing_raw_falls_back_whole_window() -> None:
    bars = [_bar(1.0, 2.0), _bar(1.1, None), _bar(1.2, 2.4)]
    prices, basis = raw_price_series(bars, 3)
    assert basis == "qfq_fallback"
    assert prices == [1.0, 1.1, 1.2]

    prices, basis = raw_price_series(bars, 3, fallback=False)
    assert prices is None
    assert basis == "missing"


def test_raw_last_price() -> None:
    assert raw_last_price(_bar(1.0, 2.0)) == (2.0, "raw")
    assert raw_last_price(_bar(1.0, None)) == (1.0, "qfq_fallback")
    assert raw_last_price(_bar(1.0, None), fallback=False) == (None, "missing")
