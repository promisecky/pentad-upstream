"""定时任务页的 API 契约：任务清单、执行逻辑、影响数据与下次执行时间。"""

from __future__ import annotations

from datetime import datetime

import pytest

from domains.marketdata.repositories import calendar as calendar_repo
from domains.shared.db import get_conn
from pages.jobs import router
from pipelines.refresh import scheduler


def test_schedule_api_lists_all_tasks_with_logic(monkeypatch: pytest.MonkeyPatch) -> None:
    calendar_repo.replace_all(["2026-11-20", "2026-11-23", "2026-11-24"])
    monkeypatch.setattr(
        scheduler,
        "status",
        lambda: {
            "state": "idle",
            "slot": None,
            "stage": None,
            "signal_date": None,
            "started_at": None,
            "finished_at": None,
            "detail": None,
            "next_run": None,
            "done": {},
            "last_tick_at": "2026-11-23 01:00:00",
        },
    )

    data = router.build_schedules(datetime(2026, 11, 23, 1, 0))  # noqa: DTZ001 - 与应用内 naive 本地时间一致
    tasks = {task["id"]: task for task in data["tasks"]}

    assert list(tasks) == ["tick", "shares", "close", "late", "core_cycle"]
    assert data["server_now"] == "2026-11-23 01:00:00"
    assert tasks["tick"]["schedule"] == "每 60 秒"
    assert tasks["tick"]["next_run"] is None
    assert tasks["close"]["short_schedule"] == "18:30"
    assert tasks["close"]["next_run"] == "2026-11-23 18:30:00"
    assert tasks["late"]["next_run"] == "2026-11-23 22:30:00"
    assert tasks["shares"]["next_run"] == "2026-11-24 00:20:00"
    assert tasks["core_cycle"]["scheduled"] is False
    assert tasks["core_cycle"]["next_run"] is None
    assert "不固定周几" in tasks["core_cycle"]["schedule"]
    assert any("周四" in note for note in tasks["core_cycle"]["notes"])
    for task in tasks.values():
        assert task["purpose"]
        assert task["affects"]
        assert task["steps"]
        assert task["notes"]


def test_core_cycle_next_run_uses_latest_node(monkeypatch: pytest.MonkeyPatch) -> None:
    days = ["2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20", "2026-11-23"]
    calendar_repo.replace_all(days)
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO etf_daily (date, code, close) VALUES (?, ?, ?)",
            ("2026-11-20", "510300", 1.0),
        )
    monkeypatch.setattr(
        scheduler,
        "status",
        lambda: {
            "state": "idle",
            "slot": None,
            "stage": None,
            "signal_date": None,
            "started_at": None,
            "finished_at": None,
            "detail": None,
            "next_run": None,
            "done": {},
            "last_tick_at": None,
        },
    )

    data = router.build_schedules(datetime(2026, 11, 23, 1, 0))  # noqa: DTZ001
    core = next(task for task in data["tasks"] if task["id"] == "core_cycle")
    # 锚点起每 5 个交易日：11-16 是上一个节点，11-23 是下一个节点。
    assert core["last_done"] == "2026-11-16"
    assert core["next_run"] == "2026-11-23 18:30:00"
