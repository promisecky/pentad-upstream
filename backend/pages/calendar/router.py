"""系统日历读接口：中国数据、政策会议窗口、Pentad 后台任务。"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Optional

from fastapi import APIRouter, HTTPException

from data.store import calendar_repo as trade_calendar_repo
from data.store import event_calendar_repo as event_repo
from ops import calendar_sync, scheduler
from ops.background import ProgressFn, TaskBusy, TaskRunner
from services.calendar_meta import explain_event
from services.scoring.core import rebalance

router = APIRouter(prefix="/api/calendar", tags=["calendar"])
_TASKS = TaskRunner()

POLICY_NOTE = "国常会通常每周召开，但日期不固定；本日历只展示已公布或可预计的会议窗口，不伪造具体日期。"


def _parse_day(value: str | None, default: date, field: str) -> date:
    if not value:
        return default
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"{field} 需要 YYYY-MM-DD") from exc


def _system_events(start: date, end: date, calendar: list[str]) -> list[dict[str, Any]]:
    """系统任务不落库：按交易日历和现有调度定义实时展开。"""
    trade_days = {day for day in calendar if start.isoformat() <= day <= end.isoformat()}
    nodes = {
        day
        for day in rebalance.rebalance_nodes(calendar, end=end.isoformat())
        if start.isoformat() <= day <= end.isoformat()
    }
    out: list[dict[str, Any]] = []
    cursor = start
    while cursor <= end:
        day = cursor.isoformat()
        # 份额链周一至周六 00:20；周日晚间不跑。
        if cursor.weekday() != 6:
            out.append(
                {
                    "id": f"system:shares:{day}",
                    "start_date": day,
                    "end_date": None,
                    "event_time": "00:20",
                    "region": "CN",
                    "category": "system",
                    "title": "凌晨份额链",
                    "importance": 1,
                    "status": "scheduled",
                    "source": "scheduler",
                    "source_url": "/schedules",
                    "notes": "份额 T+1 回补；详情见定时任务",
                }
            )
        if day in trade_days:
            out.extend(
                [
                    {
                        "id": f"system:close:{day}",
                        "start_date": day,
                        "end_date": None,
                        "event_time": "18:30",
                        "region": "CN",
                        "category": "system",
                        "title": "收盘主链",
                        "importance": 1,
                        "status": "scheduled",
                        "source": "scheduler",
                        "source_url": "/schedules",
                        "notes": "日K/指数/份额 → 节点 → 日度记录 → 策略账本",
                    },
                    {
                        "id": f"system:late:{day}",
                        "start_date": day,
                        "end_date": None,
                        "event_time": "22:30",
                        "region": "CN",
                        "category": "system",
                        "title": "晚间补抓链",
                        "importance": 1,
                        "status": "scheduled",
                        "source": "scheduler",
                        "source_url": "/schedules",
                        "notes": "等中证指数发布后补抓；与收盘链共用幂等步骤",
                    },
                ]
            )
        if day in nodes:
            out.append(
                {
                    "id": f"system:core:{day}",
                    "start_date": day,
                    "end_date": None,
                    "event_time": "18:30",
                    "region": "CN",
                    "category": "system",
                    "title": "5 日换仓节点",
                    "importance": 2,
                    "status": "scheduled",
                    "source": "scheduler",
                    "source_url": "/schedules",
                    "notes": "每 5 个交易日由收盘链检测；不是持有到下一节点的承诺",
                }
            )
        cursor += timedelta(days=1)
    return out


def build_calendar(
    start: date,
    end: date,
    *,
    region: str | None = "CN",
    category: str | None = None,
) -> dict[str, Any]:
    trade_days = trade_calendar_repo.all_dates()
    events = event_repo.list_events(
        start.isoformat(),
        end.isoformat(),
        region=region,
        category=category,
    )
    system = _system_events(start, end, trade_days)
    if category and category != "system":
        system = []
    if region and region != "CN":
        system = []
    all_events = sorted(
        [*events, *system],
        key=lambda item: (item["start_date"], item.get("event_time") or "99:99", item["title"]),
    )
    for event in all_events:
        event.update(explain_event(event))
    meta = event_repo.meta_dict()
    specs = [
        {
            "id": spec["id"],
            "name": spec["name"],
            "schedule": spec["schedule"],
            "short_schedule": spec["short_schedule"],
            "scheduled": spec["scheduled"],
        }
        for spec in scheduler.specs()
    ]
    return {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "region": region,
        "events": all_events,
        "system_tasks": specs,
        "policy_note": POLICY_NOTE,
        "last_synced_at": meta.get("last_success_at"),
        "last_attempt_at": meta.get("last_attempt_at"),
        "last_sync_status": meta.get("last_status"),
        "last_sync_error": meta.get("last_error"),
        "fetched_until": meta.get("fetched_until"),
        "data_until": meta.get("last_data_date"),
    }


@router.get("")
def calendar(
    start: Optional[str] = None,  # noqa: UP045
    end: Optional[str] = None,  # noqa: UP045
    region: str = "CN",
    category: Optional[str] = None,  # noqa: UP045
) -> dict[str, Any]:
    today = datetime.now().date()
    start_day = _parse_day(start, today, "start")
    end_day = _parse_day(end, today + timedelta(days=45), "end")
    if end_day < start_day:
        raise HTTPException(status_code=400, detail="end 不能早于 start")
    if (end_day - start_day).days > 366:
        raise HTTPException(status_code=400, detail="单次查询不能超过 366 天")
    return build_calendar(start_day, end_day, region=region or None, category=category or None)


def _refresh_work(progress: ProgressFn) -> dict[str, Any]:
    return calendar_sync.sync(progress)


@router.post("/refresh")
def refresh_calendar() -> dict[str, Any]:
    try:
        _TASKS.start("calendar", _refresh_work)
    except TaskBusy as error:
        raise HTTPException(status_code=409, detail="日历正在刷新") from error
    return {"state": "running"}


@router.get("/refresh/status")
def refresh_status() -> dict[str, Any]:
    return _TASKS.status("calendar")
