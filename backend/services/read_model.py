"""API 读模型缓存：只存可重建的响应，不存事实。

`api_read_model` 由 API 读时回填（读穿）；所有读模型共用一个 `data_revision`，
由计算层在账本重建完成后写入 `app_meta`，API 只读一行，不再扫描事实表。
清理本表不会影响任何事实/账本。
"""

from __future__ import annotations

import json
import sqlite3
import time
import zlib
from datetime import datetime
from typing import Any, Callable

REVISION_KEY = "data_revision"
OVERVIEW_KEY = "strategies/overview"
COMPARE_KEY_PREFIX = "strategies/compare"
LEDGER_KEY_PREFIX = "strategies/ledger"
NODES_KEY_PREFIX = "strategies/nodes"
CACHE_LIMIT = 20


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


def get_or_build(
    conn: sqlite3.Connection,
    key: str,
    revision: str,
    builder: Callable[[], dict[str, Any]],
    prune_prefix: str | None = None,
) -> dict[str, Any]:
    """读模型命中直接返回；miss 时构建、压缩回填，并按前缀裁剪旧区间。"""
    hit = get(conn, key, revision)
    if hit is not None:
        return hit
    data = builder()
    put(conn, key, revision, data)
    if prune_prefix:
        prune(conn, prune_prefix)
    return data


def clear(conn: sqlite3.Connection, key: str | None = None) -> None:
    with conn:
        if key:
            conn.execute("DELETE FROM api_read_model WHERE key=?", (key,))
        else:
            conn.execute("DELETE FROM api_read_model")


def clear_prefix(conn: sqlite3.Connection, prefix: str) -> None:
    """清理某一类读模型（例如 strategies/compare）；事实表完全不动。"""
    with conn:
        conn.execute("DELETE FROM api_read_model WHERE key LIKE ?", (f"{prefix}%",))


def compare_key(start: str | None, end: str | None) -> str:
    """按区间缓存对比响应；None 归一为全历史/最新。"""
    return f"{COMPARE_KEY_PREFIX}:{start or 'all'}:{end or 'latest'}"


def ledger_key(strategy_id: str, start: str | None, end: str | None) -> str:
    return f"{LEDGER_KEY_PREFIX}:{strategy_id}:{start or 'all'}:{end or 'latest'}"


def nodes_key(strategy_id: str, start: str | None, end: str | None) -> str:
    return f"{NODES_KEY_PREFIX}:{strategy_id}:{start or 'all'}:{end or 'latest'}"


def prune(conn: sqlite3.Connection, prefix: str, keep: int = CACHE_LIMIT) -> None:
    """同一 revision 内只保留最近若干区间，防止用户自选区间无限增长。"""
    if keep < 1:
        keep = 1
    with conn:
        conn.execute(
            "DELETE FROM api_read_model WHERE key LIKE ? AND key NOT IN ("
            "SELECT key FROM api_read_model WHERE key LIKE ? "
            "ORDER BY generated_at DESC, key DESC LIMIT ?)",
            (f"{prefix}%", f"{prefix}%", keep),
        )


def bump_read_models(conn: sqlite3.Connection) -> None:
    """计算层在账本重建完成后调用：更新统一 revision，并丢弃旧缓存。

    旧缓存仍然可重建，清空只影响下一次请求的延迟，不影响任何事实/账本。
    """
    ensure_schema(conn)
    stamp = str(time.time_ns())
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO app_meta (key, value, updated_at) VALUES (?, ?, ?)",
            (REVISION_KEY, stamp, now),
        )
        conn.execute(
            "DELETE FROM app_meta WHERE key IN ('overview_revision', 'compare_revision')"
        )
        conn.execute("DELETE FROM api_read_model")


def revision(conn: sqlite3.Connection) -> str:
    """所有读模型共用的 revision；没有时返回 0，首次请求会建立读模型。"""
    ensure_schema(conn)
    row = conn.execute("SELECT value FROM app_meta WHERE key=?", (REVISION_KEY,)).fetchone()
    return str(row["value"]) if row is not None else "0"


def overview_revision(conn: sqlite3.Connection) -> str:
    """兼容旧调用；overview 与 compare/ledger/nodes 现在共用 data_revision。"""
    return revision(conn)


def compare_revision(conn: sqlite3.Connection) -> str:
    """兼容旧调用；overview 与 compare/ledger/nodes 现在共用 data_revision。"""
    return revision(conn)
