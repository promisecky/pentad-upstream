"""系统日历事件表：中国数据、政策会议窗口与手工维护事件。

外部数据只写 L1 日历表，页面只读；系统任务不落库，由 API 从交易日历和
scheduler 的静态定义实时生成，避免出现第二套任务定义。
"""

from __future__ import annotations

import sqlite3
from typing import Any

from data.store.database import get_conn

SCHEMA = """
CREATE TABLE IF NOT EXISTS calendar_events (
    id TEXT PRIMARY KEY,
    start_date TEXT NOT NULL,
    end_date TEXT,
    event_time TEXT,
    region TEXT NOT NULL DEFAULT 'CN',
    category TEXT NOT NULL,
    title TEXT NOT NULL,
    importance INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'scheduled',
    source TEXT NOT NULL,
    source_url TEXT,
    notes TEXT,
    actual TEXT,
    forecast TEXT,
    previous TEXT,
    fetched_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_calendar_events_start ON calendar_events (start_date);
CREATE INDEX IF NOT EXISTS idx_calendar_events_source ON calendar_events (source);
CREATE TABLE IF NOT EXISTS calendar_meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


def ensure_schema(conn: sqlite3.Connection | None = None) -> None:
    conn = conn or get_conn()
    conn.executescript(SCHEMA)
    # 老库升级：CREATE TABLE IF NOT EXISTS 不会补新列，必须显式做非破坏迁移。
    columns = {row[1] for row in conn.execute("PRAGMA table_info(calendar_events)").fetchall()}
    for name in ("actual", "forecast", "previous"):
        if name not in columns:
            conn.execute(f"ALTER TABLE calendar_events ADD COLUMN {name} TEXT")
    conn.commit()


def list_events(
    start_date: str,
    end_date: str,
    *,
    region: str | None = None,
    category: str | None = None,
) -> list[dict[str, Any]]:
    """返回与 [start_date, end_date] 有交集的事件；政策窗口按区间重叠判断。"""
    sql = (
        "SELECT id, start_date, end_date, event_time, region, category, title, "
        "importance, status, source, source_url, notes, actual, forecast, previous, fetched_at "
        "FROM calendar_events "
        "WHERE start_date <= ? AND COALESCE(end_date, start_date) >= ?"
    )
    params: list[Any] = [end_date, start_date]
    if region:
        sql += " AND region = ?"
        params.append(region)
    if category:
        sql += " AND category = ?"
        params.append(category)
    sql += " ORDER BY start_date, COALESCE(event_time, '99:99'), importance DESC, title"
    return [dict(row) for row in get_conn().execute(sql, params).fetchall()]


def replace_source(
    source: str,
    events: list[dict[str, Any]],
    start_date: str,
    end_date: str,
) -> int:
    """替换一个来源在窗口内的事件；抓取失败时调用方不调用本函数，保留旧数据。

    手工来源没有日期窗口概念，整源替换，删除已从 YAML 移除的事件。
    """
    conn = get_conn()
    with conn:
        if source == "manual":
            conn.execute("DELETE FROM calendar_events WHERE source = ?", (source,))
        else:
            conn.execute(
                "DELETE FROM calendar_events WHERE source = ? "
                "AND start_date <= ? AND COALESCE(end_date, start_date) >= ?",
                (source, end_date, start_date),
            )
        if events:
            prepared = [
                {"actual": None, "forecast": None, "previous": None, **event}
                for event in events
            ]
            conn.executemany(
                "INSERT OR REPLACE INTO calendar_events "
                "(id, start_date, end_date, event_time, region, category, title, importance, "
                "status, source, source_url, notes, actual, forecast, previous, fetched_at) "
                "VALUES (:id, :start_date, :end_date, :event_time, :region, :category, :title, "
                ":importance, :status, :source, :source_url, :notes, :actual, :forecast, :previous, :fetched_at)",
                prepared,
            )
    return len(events)



def upsert_events(events: list[dict[str, Any]]) -> int:
    """只插入/更新，不删除旧事件；用于部分日期抓取失败时保留历史数据。"""
    if not events:
        return 0
    prepared = [{"actual": None, "forecast": None, "previous": None, **event} for event in events]
    conn = get_conn()
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO calendar_events "
            "(id, start_date, end_date, event_time, region, category, title, importance, "
            "status, source, source_url, notes, actual, forecast, previous, fetched_at) "
            "VALUES (:id, :start_date, :end_date, :event_time, :region, :category, :title, "
            ":importance, :status, :source, :source_url, :notes, :actual, :forecast, :previous, :fetched_at)",
            prepared,
        )
    return len(prepared)

def set_meta(key: str, value: str | None) -> None:
    conn = get_conn()
    with conn:
        if value is None:
            conn.execute("DELETE FROM calendar_meta WHERE key = ?", (key,))
        else:
            conn.execute(
                "INSERT INTO calendar_meta (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )


def get_meta(key: str) -> str | None:
    row = get_conn().execute("SELECT value FROM calendar_meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def meta_dict() -> dict[str, str]:
    return {row["key"]: row["value"] for row in get_conn().execute("SELECT key, value FROM calendar_meta")}
