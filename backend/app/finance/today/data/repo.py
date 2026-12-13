"""今日数据快照仓储：按 (trade_date, snapshot_at, kind) 读取压缩 JSON。

本项目只读历史快照；对外 kind 为 ranking_attack / ranking_defense / full。
allweather_preview 是盘中策略物化快照，只供 /api/today/strategy 读取。
today_day 是 canonical 日槽位。
"""

from __future__ import annotations

import json
import sqlite3
import zlib
from typing import Any

from app.core.config import SNAPSHOT_RANKING_INTERVAL_SEC

KINDS = ("ranking_attack", "ranking_defense", "full")
PREVIEW_KIND = "allweather_preview"
RETENTION_DAYS = 30
# 快照节奏与 application/snapshot.py 共用同一个配置，页面只读取该值做展示。
RANKING_INTERVAL_SEC = SNAPSHOT_RANKING_INTERVAL_SEC


def _decode(blob: bytes) -> dict[str, Any]:
    return json.loads(zlib.decompress(blob).decode("utf-8"))


def latest_day(conn: sqlite3.Connection, trade_date: str | None = None) -> dict[str, Any] | None:
    if trade_date:
        row = conn.execute("SELECT * FROM today_day WHERE trade_date=?", (trade_date,)).fetchone()
    else:
        row = conn.execute("SELECT * FROM today_day ORDER BY trade_date DESC LIMIT 1").fetchone()
    if row is None:
        return None
    item = dict(row)
    item["payload"] = _decode(row["payload"])
    return item


def latest(
    conn: sqlite3.Connection,
    kind: str,
    trade_date: str | None = None,
) -> dict[str, Any] | None:
    """最新一份快照；给 trade_date 时取该日，否则取全局最新。"""
    if trade_date:
        row = conn.execute(
            "SELECT trade_date, snapshot_at, payload, generated_at FROM today_snapshot "
            "WHERE kind=? AND trade_date=? ORDER BY snapshot_at DESC LIMIT 1",
            (kind, trade_date),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT trade_date, snapshot_at, payload, generated_at FROM today_snapshot "
            "WHERE kind=? ORDER BY trade_date DESC, snapshot_at DESC LIMIT 1",
            (kind,),
        ).fetchone()
    if row is None:
        return None
    return {
        "trade_date": row["trade_date"],
        "snapshot_at": row["snapshot_at"],
        "payload": _decode(row["payload"]),
        "generated_at": row["generated_at"],
    }


def get(
    conn: sqlite3.Connection,
    kind: str,
    trade_date: str,
    snapshot_at: str,
) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT trade_date, snapshot_at, payload, generated_at FROM today_snapshot "
        "WHERE kind=? AND trade_date=? AND snapshot_at=?",
        (kind, trade_date, snapshot_at),
    ).fetchone()
    if row is None:
        return None
    return {
        "trade_date": row["trade_date"],
        "snapshot_at": row["snapshot_at"],
        "payload": _decode(row["payload"]),
        "generated_at": row["generated_at"],
    }


def times(conn: sqlite3.Connection, kind: str, trade_date: str, limit: int = 240) -> list[str]:
    rows = conn.execute(
        "SELECT snapshot_at FROM today_snapshot WHERE kind=? AND trade_date=? "
        "ORDER BY snapshot_at DESC LIMIT ?",
        (kind, trade_date, max(1, limit)),
    ).fetchall()
    return [str(row[0]) for row in rows][::-1]
