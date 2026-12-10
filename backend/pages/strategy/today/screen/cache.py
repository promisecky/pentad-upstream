"""筛选快照的读取入口: 页面只走 build_cached, 不直接触发全量重算。

单日全量筛选约 6 秒、近 4MB JSON; 页面刷新几次就会堆起多个并发重算把后端 CPU 打满。
这里做两件事:
- 落盘快照(screen_store): 命中直接反序列化, 未命中才算并覆盖;
- 单飞锁: 同一信号日的并发请求只放一个线程进 build, 其余等它写完后读快照。
"""

from __future__ import annotations

import json
import sqlite3
import threading
import zlib
from typing import Any, cast

from domains.marketdata.repositories import adjustments as adjust_repo
from domains.scoring import features
from domains.scoring.core import store as core_store
from legacy.daily_review import store
from pages.strategy.today.screen import rank
from pages.strategy.today.screen import store as screen_store

_build_locks: dict[str, threading.Lock] = {}
_lock_guard = threading.Lock()


def _lock_for(signal: str) -> threading.Lock:
    with _lock_guard:
        return _build_locks.setdefault(signal, threading.Lock())


def _source_key(conn: sqlite3.Connection, signal: str) -> tuple[str | None, str | None]:
    """快照有效性: 日度记录与所属换仓节点任一重算都会换 generated_at。"""
    day = conn.execute("SELECT generated_at FROM fitted_daily_summary WHERE signal_date = ?", (signal,)).fetchone()
    node = core_store.node_at(conn, signal)
    node_row = (
        conn.execute("SELECT generated_at FROM fitted_core_summary WHERE signal_date = ?", (node,)).fetchone()
        if node
        else None
    )
    return (day["generated_at"] if day else None, node_row["generated_at"] if node_row else None)


def _decode(
    row: tuple[str | None, str | None, float | None, str | None, bytes] | None,
    day_generated_at: str | None,
    node_generated_at: str | None,
    min_aum: float,
    qfq_revision: str | None,
) -> dict[str, Any] | None:
    if (
        row is None
        or row[0] != day_generated_at
        or row[1] != node_generated_at
        or row[2] != min_aum
        or row[3] != qfq_revision
    ):
        return None
    return cast(dict[str, Any], json.loads(zlib.decompress(row[4]).decode("utf-8")))


def _snapshot(
    conn: sqlite3.Connection,
    signal: str,
    day_generated_at: str | None,
    node_generated_at: str | None,
    min_aum: float,
    qfq_revision: str | None,
) -> dict[str, Any] | None:
    data = _decode(
        screen_store.get(conn, signal),
        day_generated_at,
        node_generated_at,
        min_aum,
        qfq_revision,
    )
    if data is None or data.get("payload_version") != rank.PAYLOAD_VERSION:
        return None
    return data


def read_raw(
    conn: sqlite3.Connection,
    signal: str,
    min_aum: float = features.DEFAULT_MIN_AUM_YI,
) -> dict[str, Any] | None:
    """读取落盘快照，但不校验行结构版本和当天记录的重算时间。

    昨日排名是当天收盘时系统实际使用的排名；次日收盘链回填/重算昨日记录时，
    生成时间会变，但这份历史排名不应因此变成「—」。这里只按日期和规模门槛取快照。
    """
    screen_store.ensure_schema(conn)
    row = screen_store.get(conn, signal)
    if row is None or row[2] != min_aum:
        return None
    current = adjust_repo.qfq_revision(conn)
    # 旧快照（qfq_revision 为空）保留兼容；新快照一旦 qfq 基准变了就不能再当昨日排名。
    if row[3] is not None and current is not None and row[3] != current:
        return None
    return cast(dict[str, Any], json.loads(zlib.decompress(row[4]).decode("utf-8")))


def previous_trading_day(conn: sqlite3.Connection, signal: str) -> str | None:
    row = conn.execute(
        "SELECT date FROM trade_calendar WHERE date < ? ORDER BY date DESC LIMIT 1",
        (signal,),
    ).fetchone()
    return row["date"] if row else None


def previous_pool(
    conn: sqlite3.Connection,
    signal: str,
    min_aum: float = features.DEFAULT_MIN_AUM_YI,
) -> tuple[dict[str, int], bool]:
    """前一交易日的全量进攻排名 + 快照是否存在。

    返回空 dict 且 available=False 表示昨日快照缺失（显示 —）；
    available=True 但某 code 不在 dict 里，表示该标的昨日不在评分池（显示「昨未入池」）。
    """
    prev = previous_trading_day(conn, signal)
    if not prev:
        return {}, False
    data = read_raw(conn, prev, min_aum)
    if not data:
        return {}, False
    return (
        {
            str(row["code"]): int(row["attack_rank"])
            for row in data.get("rows", [])
            if row.get("attack_rank") is not None
        },
        True,
    )


def previous_ranks(
    conn: sqlite3.Connection,
    signal: str,
    min_aum: float = features.DEFAULT_MIN_AUM_YI,
) -> dict[str, int]:
    """前一交易日的全量进攻排名（只要排名，不要快照可用性）。"""
    return previous_pool(conn, signal, min_aum)[0]


def latest_signal(conn: sqlite3.Connection) -> str | None:
    row = conn.execute("SELECT MAX(signal_date) FROM fitted_daily_summary").fetchone()
    return row[0] if row and row[0] else None


def warm(conn: sqlite3.Connection, signal: str | None = None) -> str | None:
    """预热筛选快照: 记录/节点每重算一次落盘快照就失效, 不预热就要等页面首次打开冷算约 7 秒。"""
    signal = signal or latest_signal(conn)
    if not signal:
        return None
    build_cached(conn, signal)
    return signal


def build_cached(
    conn: sqlite3.Connection,
    signal: str,
    min_aum: float = features.DEFAULT_MIN_AUM_YI,
) -> dict[str, Any]:
    store.ensure_schema(conn)
    core_store.ensure_schema(conn)
    screen_store.ensure_schema(conn)
    day_generated_at, node_generated_at = _source_key(conn, signal)
    qfq_revision = adjust_repo.qfq_revision(conn)
    hit = _snapshot(conn, signal, day_generated_at, node_generated_at, min_aum, qfq_revision)
    if hit is not None:
        return hit
    with _lock_for(signal):
        hit = _snapshot(conn, signal, day_generated_at, node_generated_at, min_aum, qfq_revision)
        if hit is not None:
            return hit
        data = rank.build(conn, signal, min_aum)
        payload = zlib.compress(json.dumps(data, ensure_ascii=False).encode("utf-8"))
        screen_store.put(
            conn,
            signal,
            day_generated_at,
            node_generated_at,
            min_aum,
            qfq_revision,
            payload,
        )
        return data
