"""外部日历源：中国关键数据（AkShare/百度）与人工维护的政策会议窗口。

中国没有公开的“经济数据 + 政策会议”统一 API；数据发布用 AkShare 的百度
经济日历，政策会议用 data/china_policy_calendar.yaml 维护窗口。页面只读落库
结果，不在请求路径里访问外网。
"""

from __future__ import annotations

import hashlib
import math
import re
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

DATA_SOURCE = "akshare_baidu"
DATA_SOURCE_URL = "https://finance.baidu.com/calendar"
POLICY_SOURCE = "manual"
POLICY_SOURCE_URL = "https://www.gov.cn/"
DEFAULT_POLICY_PATH = Path(__file__).resolve().parent.parent / "china_policy_calendar.yaml"

# 只保留真正会影响 A 股宏观预期的中国数据，避免把每日仓单/拍卖/持仓等噪音放进日历。
CHINA_INCLUDE = (
    "CPI",
    "PPI",
    "PMI",
    "GDP",
    "工业增加值",
    "规模以上工业",
    "社会消费品零售",
    "固定资产投资",
    "房地产开发",
    "社会融资",
    "货币供应",
    "M0",
    "M1",
    "M2",
    "新增人民币贷款",
    "贷款市场报价利率",
    "LPR",
    "中期借贷便利",
    "MLF",
    "进出口",
    "贸易",
    "外汇储备",
    "外商直接投资",
    "FDI",
    "失业率",
    "财政收入",
    "产能利用率",
    "居民人均可支配收入",
)
CHINA_EXCLUDE = (
    "仓单",
    "国债竞拍",
    "拍卖",
    "股票",
    "期货",
    "持仓",
    "每日",
    "EIA",
    "API",
    "MBA",
    "SPDR",
    "iShares",
    "ETF",
)

Progress = Callable[[int, int, str], None]


def _clean(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    return "" if text.lower() in {"nan", "none", "nat"} else text


def _importance(value: Any) -> int:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0
    if not math.isfinite(number):
        return 0
    return int(number)


def _time(value: Any) -> str | None:
    text = _clean(value)
    if not text:
        return None
    match = re.match(r"^(\d{1,2}):(\d{2})", text)
    if not match:
        return text
    return f"{int(match.group(1)):02d}:{match.group(2)}"


def _event_id(prefix: str, *parts: str) -> str:
    digest = hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:16]
    return f"{prefix}:{digest}"


def normalize_china_rows(
    rows: Iterable[dict[str, Any]], day: str, fetched_at: str | None = None
) -> list[dict[str, Any]]:
    """把百度日历的原始行过滤成少量中国关键数据事件。"""
    fetched_at = fetched_at or datetime.now().isoformat(timespec="seconds")
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        if _clean(row.get("地区")) != "中国":
            continue
        title = _clean(row.get("事件"))
        importance = _importance(row.get("重要性"))
        if not title or importance < 2:
            continue
        if any(word in title for word in CHINA_EXCLUDE):
            continue
        if not any(word in title for word in CHINA_INCLUDE):
            continue
        event = {
            "id": _event_id("cn-data", day, _time(row.get("时间")) or "", title),
            "start_date": day,
            "end_date": None,
            "event_time": _time(row.get("时间")),
            "region": "CN",
            "category": "data",
            "title": title,
            "importance": importance,
            "status": "scheduled",
            "source": DATA_SOURCE,
            "source_url": DATA_SOURCE_URL,
            "notes": f"百度股市通经济日历；重要性 {importance}",
            "actual": _clean(row.get("公布")) or None,
            "forecast": _clean(row.get("预期")) or None,
            "previous": _clean(row.get("前值")) or None,
            "fetched_at": fetched_at,
        }
        out[event["id"]] = event
    return list(out.values())


def _akshare_calendar_fn() -> Any:
    import akshare as ak

    # 1.20+ 用 macro_calendar_baidu；旧版本仍是 news_economic_baidu。
    fn = getattr(ak, "macro_calendar_baidu", None) or getattr(ak, "news_economic_baidu", None)
    if fn is None:
        raise RuntimeError("当前 akshare 没有 macro_calendar_baidu/news_economic_baidu")
    return fn


def fetch_china_calendar(
    start: date,
    end: date,
    *,
    progress: Progress | None = None,
    pause_sec: float = 0.25,
    day_timeout_sec: float = 25,
    failure_sink: list[str] | None = None,
) -> list[dict[str, Any]]:
    """逐日抓取中国数据，按重要性/关键词过滤；部分日期失败不影响其余日期。"""
    fn = _akshare_calendar_fn()
    days = [start + timedelta(days=offset) for offset in range((end - start).days + 1)]
    fetched_at = datetime.now().isoformat(timespec="seconds")
    events: dict[str, dict[str, Any]] = {}
    failures: list[str] = []
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="calendar-fetch")
    try:
        for index, day in enumerate(days, start=1):
            try:
                frame = executor.submit(
                    lambda value=day: fn(date=value.strftime("%Y%m%d"))
                ).result(timeout=day_timeout_sec)
                rows = [] if frame is None else frame.to_dict("records")
                for event in normalize_china_rows(rows, day.isoformat(), fetched_at):
                    events[event["id"]] = event
            except FutureTimeout:
                failures.append(f"{day.isoformat()}: 请求超时")
                # 第三方库可能没有自己的 timeout；放弃这个 worker，避免整周同步被单日卡死。
                executor.shutdown(wait=False)
                executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="calendar-fetch")
            except Exception as exc:  # noqa: BLE001 - 单日失败不应让整周日历为空
                failures.append(f"{day.isoformat()}: {exc}")
            if progress:
                progress(index, len(days), f"抓取中国数据 {day.isoformat()}")
            if pause_sec and index < len(days):
                time.sleep(pause_sec)
    finally:
        executor.shutdown(wait=False)
    if not events and failures:
        raise RuntimeError(f"中国日历抓取全部失败：{failures[0]}")
    for failure in failures:
        print(f"[CALENDAR] skip {failure}")
    if failure_sink is not None:
        failure_sink.extend(failures)
    return sorted(events.values(), key=lambda item: (item["start_date"], item["event_time"] or "", item["title"]))


def load_policy_events(path: Path | None = None) -> list[dict[str, Any]]:
    """读取人工维护的中国政策会议窗口；日期只代表预计窗口，不代表确认日期。"""
    import yaml

    path = path or DEFAULT_POLICY_PATH
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict) or not isinstance(raw.get("events"), list):
        raise ValueError(f"{path}: 需要 events 列表")
    fetched_at = datetime.now().isoformat(timespec="seconds")
    out: list[dict[str, Any]] = []
    for item in raw["events"]:
        if not isinstance(item, dict):
            raise ValueError(f"{path}: event 必须是 mapping")
        event_id = _clean(item.get("id"))
        title = _clean(item.get("title"))
        if not event_id or not title:
            raise ValueError(f"{path}: event 缺少 id/title")
        start = date.fromisoformat(_clean(item.get("start_date")))
        end_raw = _clean(item.get("end_date"))
        end = date.fromisoformat(end_raw) if end_raw else None
        if end and end < start:
            raise ValueError(f"{path}: {event_id} end_date 早于 start_date")
        status = _clean(item.get("status")) or "tentative"
        if status not in {"confirmed", "tentative", "scheduled"}:
            raise ValueError(f"{path}: {event_id} 非法 status={status}")
        out.append(
            {
                "id": event_id,
                "start_date": start.isoformat(),
                "end_date": end.isoformat() if end else None,
                "event_time": _time(item.get("event_time")),
                "region": "CN",
                "category": "policy",
                "title": title,
                "importance": _importance(item.get("importance")) or 3,
                "status": status,
                "source": POLICY_SOURCE,
                "source_url": _clean(item.get("source_url")) or POLICY_SOURCE_URL,
                "notes": _clean(item.get("notes")) or None,
                "actual": None,
                "forecast": None,
                "previous": None,
                "fetched_at": fetched_at,
            }
        )
    return out
