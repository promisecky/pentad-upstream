"""系统日历的周更任务：中国数据 + 政策会议窗口。

每周检查一次（服务启动后也会补一次），不阻塞 FastAPI 启动。外部抓取失败时
保留上一次成功数据，只在 meta 里记录错误；手工政策窗口即使外网失败也会更新。
"""

from __future__ import annotations

import os
import threading
from datetime import date, datetime, timedelta

from data.fetch import calendar_events
from data.store import event_calendar_repo as calendar_repo

HORIZON_DAYS = 60
SYNC_INTERVAL_DAYS = 7
CHECK_INTERVAL_SEC = 60 * 60
STARTUP_DELAY_SEC = 5

_STOP = threading.Event()
_THREAD: threading.Thread | None = None
_LOCK = threading.Lock()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def should_sync(now: datetime | None = None) -> bool:
    """成功同步超过 7 天，或已覆盖到的日期不够远时重跑。"""
    now = now or datetime.now()
    calendar_repo.ensure_schema()
    meta = calendar_repo.meta_dict()
    last_attempt = _parse(meta.get("last_attempt_at"))
    if (
        meta.get("last_status") in {"failed", "partial"}
        and last_attempt is not None
        and now - last_attempt < timedelta(hours=6)
    ):
        return False
    last_success = _parse(meta.get("last_success_at"))
    if last_success is None:
        return True
    if now - last_success >= timedelta(days=SYNC_INTERVAL_DAYS):
        return True
    fetched_until = meta.get("fetched_until")
    if not fetched_until:
        return True
    try:
        return date.fromisoformat(fetched_until) < (now.date() + timedelta(days=14))
    except ValueError:
        return True


def sync(progress: calendar_events.Progress | None = None) -> dict:
    """执行一次同步；同一时刻只允许一个实例。"""
    if not _LOCK.acquire(blocking=False):
        return {"skipped": "已有日历同步在运行"}
    try:
        calendar_repo.ensure_schema()
        today = datetime.now().date()
        start = today.replace(day=1)
        end = today + timedelta(days=HORIZON_DAYS)
        errors: list[str] = []
        manual_count = 0
        data_count = 0

        try:
            manual = calendar_events.load_policy_events()
            manual_count = calendar_repo.replace_source("manual", manual, start.isoformat(), end.isoformat())
        except Exception as exc:  # noqa: BLE001 - 手工文件错误不能阻断数据日历
            errors.append(f"政策会议: {exc}")

        try:
            failures: list[str] = []
            events = calendar_events.fetch_china_calendar(start, end, progress=progress, failure_sink=failures)
            if events:
                if failures:
                    # 403/限流时只合并成功日期，绝不整窗删除旧数据。
                    data_count = calendar_repo.upsert_events(events)
                    errors.append(f"中国数据: {len(failures)} 天抓取失败，已保留旧数据")
                else:
                    data_count = calendar_repo.replace_source(
                        calendar_events.DATA_SOURCE, events, start.isoformat(), end.isoformat()
                    )
                calendar_repo.set_meta("last_data_date", max(event["start_date"] for event in events))
            else:
                errors.append("中国数据: 未抓到任何事件")
        except Exception as exc:  # noqa: BLE001 - 外网/第三方源失败时保留上次数据
            errors.append(f"中国数据: {exc}")

        status = "ok" if not errors else ("partial" if data_count or manual_count else "failed")
        calendar_repo.set_meta("last_attempt_at", _now())
        if status == "ok":
            calendar_repo.set_meta("last_success_at", _now())
        calendar_repo.set_meta("last_status", status)
        calendar_repo.set_meta("last_error", "; ".join(errors) if errors else None)
        calendar_repo.set_meta("last_manual_count", str(manual_count))
        calendar_repo.set_meta("last_data_count", str(data_count))
        calendar_repo.set_meta("horizon_start", start.isoformat())
        calendar_repo.set_meta("fetched_until", end.isoformat())
        return {
            "status": status,
            "manual": manual_count,
            "data": data_count,
            "horizon_start": start.isoformat(),
            "fetched_until": end.isoformat(),
            "errors": errors,
        }
    finally:
        _LOCK.release()


def _loop() -> None:
    _STOP.wait(STARTUP_DELAY_SEC)
    while not _STOP.is_set():
        try:
            if should_sync():
                result = sync()
                print(f"[CALENDAR] sync {result}")
        except Exception as exc:  # noqa: BLE001 - 后台线程不能因一次异常退出
            print(f"[CALENDAR] sync failed: {exc}")
        _STOP.wait(CHECK_INTERVAL_SEC)


def start() -> None:
    """启动周更线程；测试用 DAILYSCOPE_CALENDAR_AUTOSYNC=0 关闭。"""
    global _THREAD
    if os.environ.get("DAILYSCOPE_CALENDAR_AUTOSYNC", "1") == "0":
        return
    if _THREAD and _THREAD.is_alive():
        return
    _STOP.clear()
    _THREAD = threading.Thread(target=_loop, daemon=True, name="calendar-sync")
    _THREAD.start()


def stop() -> None:
    _STOP.set()
