"""调度时间表：独立任务 + 盘中/盘后两条流图。

- ETF 清单：每日 00:05；新增 ETF 自动分类：每日 00:20（清单刷新后）
- 日历：每日 00:10
- 份额：每日 00:10（补上一个交易日，T+1）
- 盘中快照：交易日 09:15–11:30 / 13:00–15:05，每 60 秒（行情/宏观/排名/策略同批写入）
- 盘后确认：交易日 18:30 / 22:30（22:30 覆盖 18:30 未完成或需要最终重跑）

重建不在这里：它是手动冷启动。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable, Protocol

from app.application.runtime.tasks import Report, TaskRunner
from app.core.config import SNAPSHOT_INTERVAL_SEC

SETTLEMENT_TIMES = ((18, 30), (22, 30))
RETRY_COOLDOWN_SEC = 600
ETF_CLASSIFY_RETRY_COOLDOWN_SEC = 1800


class SchedulerApp(Protocol):
    calendar: Any
    etf_list: Any
    etf_auto_classify: Any
    shares: Any
    settlement: Any
    snapshot: Any
    today: Any
    dejavu: Any
    hpi: Any
    tasks: TaskRunner


@dataclass(frozen=True)
class DueJob:
    key: str
    task: str
    fn: Callable[[Report], Any]


def _run_and_warm(app: SchedulerApp, report: Any, run: Any) -> Any:
    """执行写任务并在成功后预热今日页内存缓存（预热 best-effort，不影响任务结果）。"""
    result = run()
    app.today.warm()
    return result


def _run_dejavu_hpi(app: SchedulerApp, day: str, report: Any) -> dict[str, Any]:
    """19:10 共识簇链：先刷 etf_dejavu（档案优先），成功后再写 HPI 象限事实。

    顺序即依赖：象限层读当日 pct_2y，dejavu 未写成功时象限自然缺腿跳过；
    两步各自幂等，任务重试安全。返回两步回执合并，供 TaskRunner 记录。
    """
    dejavu = app.dejavu.run(day, report=report)
    hpi = app.hpi.run(day, report=report)
    return {"dejavu": dejavu, "hpi": hpi}


def _at_or_after(now: datetime, at: tuple[int, int]) -> bool:
    return (now.hour, now.minute) >= at


def _snapshot_window(now: datetime) -> bool:
    hm = (now.hour, now.minute)
    return (9, 15) <= hm < (11, 30) or (13, 0) <= hm < (15, 5)


def due_jobs(
    app: SchedulerApp, now: datetime, last_snapshot_at: datetime | None
) -> list[DueJob]:
    """返回当前时刻所有到期、且今天对应槽位还没成功/未在跑的任务。"""
    today = now.date().isoformat()
    jobs: list[DueJob] = []

    # 0) ETF 清单：每天 00:05，先于 00:10 的日历/份额刷新
    if _at_or_after(now, (0, 5)):
        key = f"etf_list:{today}"
        if (
            not app.tasks.was_successful(key)
            and not app.tasks.is_active(key)
            and app.tasks.can_retry(key, RETRY_COOLDOWN_SEC)
        ):
            jobs.append(DueJob(key, "刷新 ETF 清单", lambda report: app.etf_list.run(report)))

    # 1) 交易日历：每天 00:10（含周末）
    if _at_or_after(now, (0, 10)):
        key = f"calendar:{today}"
        if (
            not app.tasks.was_successful(key)
            and not app.tasks.is_active(key)
            and app.tasks.can_retry(key, RETRY_COOLDOWN_SEC)
        ):
            jobs.append(DueJob(key, "刷新交易日历", lambda report: app.calendar.run(report)))

    # 2) 份额：每天 00:10，补上一个交易日（T+1）
    if _at_or_after(now, (0, 10)):
        previous = (now.date() - timedelta(days=1)).isoformat()
        target = app.calendar.last_trading_day(previous)
        if target:
            key = f"shares:{target}"
            if (
                not app.tasks.was_successful(key)
                and not app.tasks.is_active(key)
                and app.tasks.can_retry(key, RETRY_COOLDOWN_SEC)
            ):
                jobs.append(
                    DueJob(
                        key,
                        "补全份额",
                        lambda report, target=target: app.shares.run(target, report=report),
                    )
                )

    # 2.5) 新增 ETF 自动分类：每天 00:20，且当天 ETF 清单刷新成功后才检查未分类标的
    if _at_or_after(now, (0, 20)) and app.tasks.was_successful(f"etf_list:{today}"):
        key = f"etf_auto_classify:{today}"
        if (
            not app.tasks.was_successful(key)
            and not app.tasks.is_active(key)
            and app.tasks.can_retry(key, ETF_CLASSIFY_RETRY_COOLDOWN_SEC)
        ):
            jobs.append(
                DueJob(
                    key,
                    "新增 ETF 自动分类",
                    lambda report: app.etf_auto_classify.run(report),
                )
            )

    # 3) 盘后确认：交易日 18:30 / 22:30；只看最新的到期检查点
    if app.calendar.is_trading_day(today):
        due = [at for at in SETTLEMENT_TIMES if _at_or_after(now, at)]
        if due:
            hour, minute = due[-1]
            key = f"settlement:{today}:{hour:02d}:{minute:02d}"
            if (
                not app.tasks.was_successful(key)
                and not app.tasks.is_active(key)
                and app.tasks.can_retry(key, RETRY_COOLDOWN_SEC)
            ):
                jobs.append(
                    DueJob(
                        key,
                        "盘后确认",
                        lambda report, day=today: _run_and_warm(
                            app, report, lambda: app.settlement.run(day, now=now, report=report)
                        ),
                    )
                )

    # 3.5) 共识簇链：交易日 19:10 先刷 dejavu（档案优先，采集器 15:35 已落档），
    #      再写 HPI 象限事实；同一 TaskRunner 任务串行，保证象限读到当日 pct_2y。
    if app.calendar.is_trading_day(today) and _at_or_after(now, (19, 10)):
        key = f"etf_dejavu:{today}"
        if (
            not app.tasks.was_successful(key)
            and not app.tasks.is_active(key)
            and app.tasks.can_retry(key, RETRY_COOLDOWN_SEC)
        ):
            jobs.append(
                DueJob(
                    key,
                    "刷新路径重复度+共识簇",
                    lambda report, day=today: _run_dejavu_hpi(app, day, report),
                )
            )

    # 4) 盘中快照：交易时段每 60 秒统一执行一轮，一次抓取同批写入宏观/排名/策略
    if app.calendar.is_trading_day(today) and _snapshot_window(now):
        elapsed = (
            None if last_snapshot_at is None else (now - last_snapshot_at).total_seconds()
        )
        if elapsed is None or elapsed >= SNAPSHOT_INTERVAL_SEC:
            if not app.tasks.is_active("snapshot:"):
                key = f"snapshot:{now.strftime('%Y-%m-%dT%H:%M:%S')}"
                jobs.append(
                    DueJob(
                        key,
                        "盘中快照",
                        lambda report: _run_and_warm(app, report, lambda: app.snapshot.run(now=now, report=report)),
                    )
                )

    return jobs
