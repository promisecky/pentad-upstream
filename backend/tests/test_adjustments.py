"""公司行为仿射事件: 检测、应用、一次性推导与时点还原。"""

from __future__ import annotations

from domains.marketdata import adjustments as adj


def _bars(dates: list[str], closes: list[float]) -> list[dict]:
    return [
        {"date": d, "open": c, "high": c, "low": c, "close": c, "volume": 100.0}
        for d, c in zip(dates, closes)
    ]


def test_infer_512700_cash_dividend_offset() -> None:
    pre = ["2026-11-20", "2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27", "2026-11-30"]
    post = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07"]
    stored = _bars(pre + post, [1.655, 1.645, 1.654, 1.653, 1.665, 1.638, 1.617, 1.574, 1.568, 1.565, 1.57, 1.58])
    pre_qfq = [1.605, 1.595, 1.604, 1.603, 1.615, 1.588, 1.567]
    source = _bars(pre + post, pre_qfq + [1.574, 1.568, 1.565, 1.57, 1.58])

    event = adj.infer_overlap_event(source, stored)

    assert event is not None
    assert event.ex_date == "2026-12-01"
    assert abs(event.factor - 1.0) < 1e-9
    assert abs(event.offset + 0.05) < 1e-9
    assert event.kind == "cash_dividend"


def test_infer_split_factor() -> None:
    pre = ["2026-01-05", "2026-01-06", "2026-01-07"]
    post = ["2026-01-08", "2026-01-09", "2026-01-12"]
    stored = _bars(pre + post, [2.0, 2.1, 2.05, 1.0, 1.01, 1.02])
    source = _bars(pre + post, [1.0, 1.05, 1.025, 1.0, 1.01, 1.02])

    event = adj.infer_overlap_event(source, stored)

    assert event is not None
    assert abs(event.factor - 0.5) < 1e-9
    assert abs(event.offset) < 1e-9
    assert event.kind == "share_split"


def test_reject_one_day_bad_bar() -> None:
    dates = ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08", "2026-01-09"]
    stored = _bars(dates, [1.0, 1.0, 1.0, 1.0, 1.0])
    source = _bars(dates, [1.0, 1.0, 1.02, 1.0, 1.0])

    assert adj.infer_overlap_event(source, stored) is None


def test_identity_and_insufficient_edges() -> None:
    dates = ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"]
    same = _bars(dates, [1.0, 1.1, 1.2, 1.3])
    assert adj.infer_overlap_event(same, same) is None

    changed_last = _bars(dates, [1.0, 1.1, 1.2, 1.4])
    assert adj.infer_overlap_event(changed_last, same) is None  # 没有 identity 尾部

    changed_first = _bars(dates, [1.1, 1.1, 1.2, 1.3])
    assert adj.infer_overlap_event(changed_first, same) is None  # 前段样本不足


def test_apply_transform_keeps_volume() -> None:
    bar = {"date": "2026-12-01", "open": 2.0, "high": 2.2, "low": 1.9, "close": 2.1, "volume": 123.0}
    out = adj.apply_transform_to_bar(bar, 0.5, 0.0)
    assert out["close"] == 1.05
    assert out["open"] == 1.0
    assert out["volume"] == 123.0
    assert bar["close"] == 2.1


def test_derive_events_from_raw_qfq_two_dividends() -> None:
    dates = [f"2026-01-{day:02d}" for day in range(5, 14)]
    raw = [1.60, 1.62, 1.61, 1.58, 1.59, 1.60, 1.57, 1.58, 1.59]
    qfq = [r - 0.10 for r in raw[:3]] + [r - 0.05 for r in raw[3:6]] + list(raw[6:])

    events = adj.derive_events_from_raw_qfq(dict(zip(dates, raw)), dict(zip(dates, qfq)))

    assert [e.ex_date for e in events] == ["2026-01-08", "2026-01-11"]
    assert all(abs(e.factor - 1.0) < 1e-9 for e in events)
    assert [round(e.offset, 4) for e in events] == [-0.05, -0.05]


def test_qfq_asof_undoes_future_event() -> None:
    bars = _bars(["2026-11-30", "2026-12-01"], [1.567, 1.574])
    events = [{"ex_date": "2026-12-01", "factor": 1.0, "offset": -0.05}]

    before = adj.qfq_asof_bars(bars, events, "2026-11-30")
    after = adj.qfq_asof_bars(bars, events, "2026-12-01")

    assert abs(before[0]["close"] - 1.617) < 1e-9
    assert abs(after[0]["close"] - 1.567) < 1e-9
