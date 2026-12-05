"""API 读模型缓存：只存可重建的响应，不存事实。

`api_read_model` 由 API 读时回填（读穿）；revision 由计算层在账本重建完成后写入
`app_meta`，API 只读一行，不再扫描事实表。清理本表不会影响任何事实/账本。
"""

from __future__ import annotations

import json
import sqlite3
import time
import zlib
from datetime import datetime
from typing import Any

OVERVIEW_KEY = "strategies/overview"
OVERVIEW_REVISION_KEY = "overview_revision"


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS api_read_model ("
        "key TEXT PRIMARY KEY, revision TEXT NOT NULL, "
        "generated_at TEXT NOT NULL, payload BLOB NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS app_meta ("
        "key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )


def get(conn: sqlite3.Connection, key: str, revision: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT revision, payload FROM api_read_model WHERE key=?", (key,)).fetchone()
    if row is None or row["revision"] != revision:
        return None
    return json.loads(zlib.decompress(row["payload"]).decode("utf-8"))


def put(conn: sqlite3.Connection, key: str, revision: str, data: dict[str, Any]) -> None:
    payload = zlib.compress(
        json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO api_read_model (key, revision, generated_at, payload) "
            "VALUES (?, ?, ?, ?)",
            (key, revision, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), payload),
        )


def clear(conn: sqlite3.Connection, key: str | None = None) -> None:
    with conn:
        if key:
            conn.execute("DELETE FROM api_read_model WHERE key=?", (key,))
        else:
            conn.execute("DELETE FROM api_read_model")


def bump_overview(conn: sqlite3.Connection) -> None:
    """由计算层在账本重建完成后调用；API 不再为 revision 扫事实表。"""
    ensure_schema(conn)
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO app_meta (key, value, updated_at) VALUES (?, ?, ?)",
            (
                OVERVIEW_REVISION_KEY,
                str(time.time_ns()),
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            ),
        )


def overview_revision(conn: sqlite3.Connection) -> str:
    """读计算层写入的 revision；没有时返回 0，首次请求会建立读模型。"""
    ensure_schema(conn)
    row = conn.execute(
        "SELECT value FROM app_meta WHERE key=?", (OVERVIEW_REVISION_KEY,)
    ).fetchone()
    return str(row["value"]) if row is not None else "0"
