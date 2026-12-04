"""系统日历：中国数据过滤、政策窗口、系统任务展开。"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from data.fetch.calendar_events import load_policy_events, normalize_china_rows
from data.store import calendar_repo, event_calendar_repo
from pages.calendar import router
from services.calendar_meta import explain_event
from services.scoring.core import rebalance


def test_normalize_china_rows_filters_noise_and_non_china() -> None:
    rows = [
        {
            "地区": "中国",
            "事件": "中国11月CPI年率(%)",
            "时间": "9:30",
            "重要性": 2,
            "公布": "0.4",
            "预期": "0.5",
            "前值": "0.2",
        },
        {"地区": "中国", "事件": "中国11月M2货币供应年率(%)", "时间": "16:00", "重要性": 2},
        {"地区": "中国", "事件": "中国12月1日上期所每日仓单变动-铜(吨)", "时间": "15:10", "重要性": 2},
        {"地区": "中国", "事件": "中国11月CPI月率(%)", "时间": "9:30", "重要性": 1},
        {"地区": "美国", "事件": "美国11月CPI年率", "时间": "21:30", "重要性": 2},
    ]
    events = normalize_china_rows(rows, "2026-12-09", fetched_at="2026-12-01T00:00:00")

    assert [event["title"] for event in events] == ["中国11月CPI年率(%)", "中国11月M2货币供应年率(%)"]
    assert events[0]["event_time"] == "09:30"
    assert events[0]["category"] == "data"
    assert events[0]["actual"] == "0.4"
    assert events[0]["forecast"] == "0.5"
    assert events[0]["previous"] == "0.2"
    assert events[0]["region"] == "CN"
    assert all(event["importance"] >= 2 for event in events)


def test_explain_event_classifies_layers_and_reading_guide() -> None:
    cpi = explain_event({"title": "中国11月CPI年率(%)", "category": "data"})
    assert cpi["layer"] == "inflation"
    assert "通胀" in cpi["why"]
    assert "核心 CPI" in cpi["watch"]

    credit = explain_event({"title": "中国11月社会融资规模-年初至今(亿元)", "category": "data"})
    assert credit["layer"] == "liquidity"
    assert "M1-M2" in credit["watch"]

    policy = explain_event({"title": "中央经济工作会议（预计）", "category": "policy"})
    assert policy["layer"] == "policy"
    assert "次年" in policy["why"]


def test_policy_calendar_windows_are_tentative_and_valid() -> None:
    events = load_policy_events()
    assert events
    for event in events:
        assert event["category"] == "policy"
        assert event["start_date"]
        assert event["end_date"] is None or event["end_date"] >= event["start_date"]
        assert event["status"] == "tentative"
    assert any("中央经济工作会议" in event["title"] for event in events)


def test_build_calendar_merges_macro_and_system_tasks() -> None:
    days = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07"]
    calendar_repo.replace_all(days)
    all_dates = calendar_repo.all_dates()
    nodes = rebalance.rebalance_nodes(all_dates, end="2026-12-07")
    assert nodes, "测试交易日必须覆盖一个换仓节点"

    event_calendar_repo.replace_source(
        "manual",
        [
            {
                "id": "test-policy",
                "start_date": "2026-12-03",
                "end_date": "2026-12-04",
                "event_time": None,
                "region": "CN",
                "category": "policy",
                "title": "测试政策会议（预计）",
                "importance": 3,
                "status": "tentative",
                "source": "manual",
                "source_url": "https://www.gov.cn/",
                "notes": "测试窗口",
                "fetched_at": "2026-12-01T00:00:00",
            }
        ],
        "2026-12-01",
        "2026-12-07",
    )

    data = router.build_calendar(date(2026, 12, 1), date(2026, 12, 7), category=None)
    events = data["events"]
    titles = [event["title"] for event in events]

    assert "测试政策会议（预计）" in titles
    policy_event = next(event for event in events if event["title"] == "测试政策会议（预计）")
    assert policy_event["layer"] == "policy"
    assert policy_event["why"]
    assert policy_event["watch"]
    assert any(event["event_time"] == "18:30" and event["title"] == "收盘主链" for event in events)
    assert any(event["event_time"] == "00:20" and event["title"] == "凌晨份额链" for event in events)
    assert any(event["title"] == "5 日换仓节点" for event in events)
    assert data["policy_note"]
    assert data["start_date"] == "2026-12-01"

    only_system = router.build_calendar(date(2026, 12, 1), date(2026, 12, 7), category="system")
    assert all(event["category"] == "system" for event in only_system["events"])


def test_should_sync_uses_success_age() -> None:
    from ops import calendar_sync

    assert calendar_sync.should_sync(datetime(2026, 12, 1, 12, 0)) is True  # noqa: DTZ001
    event_calendar_repo.set_meta("last_success_at", "2026-12-01T11:00:00")
    event_calendar_repo.set_meta("fetched_until", (date(2026, 12, 1) + timedelta(days=60)).isoformat())
    assert calendar_sync.should_sync(datetime(2026, 12, 2, 12, 0)) is False  # noqa: DTZ001
    assert calendar_sync.should_sync(datetime(2026, 12, 9, 12, 0)) is True  # noqa: DTZ001


def test_partial_fetch_keeps_previous_data(monkeypatch) -> None:
    from data.fetch import calendar_events
    from ops import calendar_sync

    old = {
        "id": "old-data",
        "start_date": "2026-12-05",
        "end_date": None,
        "event_time": "09:30",
        "region": "CN",
        "category": "data",
        "title": "中国11月旧数据",
        "importance": 2,
        "status": "scheduled",
        "source": calendar_events.DATA_SOURCE,
        "source_url": calendar_events.DATA_SOURCE_URL,
        "notes": None,
        "actual": None,
        "forecast": None,
        "previous": None,
        "fetched_at": "2026-12-01T00:00:00",
    }
    new = {**old, "id": "new-data", "start_date": "2026-12-06", "title": "中国11月新数据"}

    event_calendar_repo.upsert_events([old])

    def fake_fetch(start, end, *, progress=None, failure_sink=None, **kwargs):
        if failure_sink is not None:
            failure_sink.append("2026-12-01: 403")
        return [new]

    monkeypatch.setattr(calendar_events, "fetch_china_calendar", fake_fetch)
    result = calendar_sync.sync()

    assert result["status"] == "partial"
    events = event_calendar_repo.list_events("2026-12-01", "2026-12-31")
    assert {event["id"] for event in events} >= {"old-data", "new-data"}
