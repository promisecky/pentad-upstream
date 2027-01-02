"""调度时间表：日历/份额独立，盘后只看最新检查点，盘中每 60 秒。"""

from __future__ import annotations

from datetime import datetime


class _Tasks:
    def __init__(
        self,
        success: set[str] | None = None,
        active: set[str] | None = None,
        retry_blocked: set[str] | None = None,
    ) -> None:
        self.success = success or set()
        self.active = active or set()
        self.retry_blocked = retry_blocked or set()

    def was_successful(self, key: str) -> bool:
        return key in self.success

    def is_active(self, prefix: str | None = None) -> bool:
        return any(key.startswith(prefix or "") for key in self.active)

    def can_retry(self, key: str, cooldown_sec: float) -> bool:
        return key not in self.retry_blocked


class _Calendar:
    def __init__(self, trading_days: set[str], previous: dict[str, str]) -> None:
        self.trading_days = trading_days
        self.previous = previous

    def is_trading_day(self, day: str) -> bool:
        return day in self.trading_days

    def last_trading_day(self, day: str) -> str | None:
        return self.previous.get(day)


class _Action:
    def __init__(self) -> None:
        self.calls = 0

    def run(self, *args, **kwargs):
        self.calls += 1
        return {}


class _App:
    def __init__(
        self,
        success: set[str] | None = None,
        active: set[str] | None = None,
        retry_blocked: set[str] | None = None,
    ) -> None:
        self.calendar = _Calendar(
            {"2026-12-14"},
            {"2026-12-13": "2026-12-11", "2026-12-12": "2026-12-11"},
        )
        self.etf_list = _Action()
        self.etf_auto_classify = _Action()
        self.shares = _Action()
        self.settlement = _Action()
        self.snapshot = _Action()
        self.today = _Action()
        self.dejavu = _Action()
        self.hpi = _Action()
        self.tasks = _Tasks(success, active, retry_blocked)


def test_calendar_and_shares_are_independent_midnight_jobs():
    from app.scheduler.plan import due_jobs

    app = _App()
    assert {job.key for job in due_jobs(app, datetime(2026, 12, 14, 0, 9), None)} == {
        "etf_list:2026-12-14"
    }
    keys = {job.key for job in due_jobs(app, datetime(2026, 12, 14, 0, 10), None)}
    assert keys == {"etf_list:2026-12-14", "calendar:2026-12-14", "shares:2026-12-11"}

    app = _App(success={"etf_list:2026-12-14", "calendar:2026-12-14"})
    keys = {job.key for job in due_jobs(app, datetime(2026, 12, 14, 0, 10), None)}
    assert keys == {"shares:2026-12-11"}


def test_failed_job_waits_for_cooldown():
    from app.scheduler.plan import due_jobs

    app = _App(retry_blocked={"calendar:2026-12-14"})
    keys = {job.key for job in due_jobs(app, datetime(2026, 12, 14, 0, 10), None)}
    assert keys == {"etf_list:2026-12-14", "shares:2026-12-11"}


def test_new_etf_auto_classify_runs_daily_after_etf_list():
    from app.scheduler.plan import due_jobs

    app = _App(success={"etf_list:2026-12-14", "calendar:2026-12-14", "shares:2026-12-11"})
    assert due_jobs(app, datetime(2026, 12, 14, 0, 19), None) == []
    keys = {job.key for job in due_jobs(app, datetime(2026, 12, 14, 0, 20), None)}
    assert keys == {"etf_auto_classify:2026-12-14"}

    waiting_list = _App(success={"calendar:2026-12-14", "shares:2026-12-11"})
    keys = {job.key for job in due_jobs(waiting_list, datetime(2026, 12, 14, 0, 20), None)}
    assert keys == {"etf_list:2026-12-14"}

    done = _App(
        success={
            "etf_list:2026-12-14",
            "calendar:2026-12-14",
            "shares:2026-12-11",
            "etf_auto_classify:2026-12-14",
        }
    )
    assert due_jobs(done, datetime(2026, 12, 14, 0, 20), None) == []

    blocked = _App(
        success={"etf_list:2026-12-14", "calendar:2026-12-14", "shares:2026-12-11"},
        retry_blocked={"etf_auto_classify:2026-12-14"},
    )
    keys = {job.key for job in due_jobs(blocked, datetime(2026, 12, 14, 0, 20), None)}
    assert "etf_auto_classify:2026-12-14" not in keys


def test_settlement_only_runs_latest_due_checkpoint():
    from app.scheduler.plan import due_jobs

    app = _App(
        success={
            "etf_list:2026-12-14",
            "calendar:2026-12-14",
            "shares:2026-12-11",
            "etf_auto_classify:2026-12-14",
        }
    )
    keys = {job.key for job in due_jobs(app, datetime(2026, 12, 14, 18, 30), None)}
    assert keys == {"settlement:2026-12-14:18:30"}

    keys = {job.key for job in due_jobs(app, datetime(2026, 12, 14, 22, 30), None)}
    assert keys == {"settlement:2026-12-14:22:30", "etf_dejavu:2026-12-14"}


def test_dejavu_runs_after_close_on_trading_day():
    """19:10 起触发路径重复度刷新；非交易日与 19:10 前不触发。"""
    from app.scheduler.plan import due_jobs

    app = _App(
        success={
            "etf_list:2026-12-14",
            "calendar:2026-12-14",
            "shares:2026-12-11",
            "etf_auto_classify:2026-12-14",
            "settlement:2026-12-14:18:30",
        }
    )
    jobs = due_jobs(app, datetime(2026, 12, 14, 19, 10), None)
    assert {job.key for job in jobs} == {"etf_dejavu:2026-12-14"}
    # 任务链：同一 DueJob 内先 dejavu 后 hpi（象限层依赖当日 pct_2y）
    jobs[0].fn(report=None)
    assert app.dejavu.calls == 1 and app.hpi.calls == 1
    keys = {job.key for job in due_jobs(app, datetime(2026, 12, 14, 19, 9), None)}
    assert "etf_dejavu:2026-12-14" not in keys
    keys = {job.key for job in due_jobs(app, datetime(2026, 12, 13, 19, 30), None)}
    assert "etf_dejavu:2026-12-13" not in keys  # 12-13 非交易日


def test_snapshot_runs_every_60_seconds_in_session():
    from app.scheduler.plan import due_jobs

    app = _App(
        success={
            "etf_list:2026-12-14",
            "calendar:2026-12-14",
            "shares:2026-12-11",
            "etf_auto_classify:2026-12-14",
        }
    )
    assert due_jobs(app, datetime(2026, 12, 14, 9, 14), None) == []

    first = due_jobs(app, datetime(2026, 12, 14, 9, 15), None)
    assert [job.key for job in first] == ["snapshot:2026-12-14T09:15:00"]

    assert due_jobs(app, datetime(2026, 12, 14, 9, 15, 59), datetime(2026, 12, 14, 9, 15)) == []
    later = due_jobs(app, datetime(2026, 12, 14, 9, 16), datetime(2026, 12, 14, 9, 15))
    assert [job.key for job in later] == ["snapshot:2026-12-14T09:16:00"]

    assert due_jobs(app, datetime(2026, 12, 14, 11, 30), None) == []
    assert [job.key for job in due_jobs(app, datetime(2026, 12, 14, 13, 0), None)] == [
        "snapshot:2026-12-14T13:00:00"
    ]
    assert due_jobs(app, datetime(2026, 12, 14, 15, 5), None) == []


def test_snapshot_and_settlement_jobs_warm_today_cache() -> None:
    """快照/结算任务函数执行成功后必须预热今日页缓存（写侧预热契约）。"""
    from app.scheduler.plan import due_jobs

    calls: list[str] = []

    class _Today:
        def warm(self) -> None:
            calls.append("warm")

    class _Snapshot:
        def run(self, now=None, report=None):
            calls.append("snapshot")
            return {"ok": True}

    app = _App()  # 复用模块 fake：2026-12-14 为交易日
    app.snapshot = _Snapshot()
    app.today = _Today()

    jobs = due_jobs(app, datetime(2026, 12, 14, 10, 30), None)
    snapshot_job = next(job for job in jobs if job.key.startswith("snapshot:"))
    snapshot_job.fn(lambda _msg: None)
    assert calls == ["snapshot", "warm"]
