"""SQLite 连接与 schema（原始数据层）。

表结构只表达"原始数据", 不含任何指标/信号; 拟合层数据另起表前缀 fitted_*
(本期不建)。upsert 一律 COALESCE 保护, 新数据缺字段不得清空已有值。
"""

from __future__ import annotations

import sqlite3
import threading

from domains.shared.config import DB_PATH, HOME

SCHEMA = """
CREATE TABLE IF NOT EXISTS etfs (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    fund_type TEXT,
    list_date TEXT,
    track_index TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    last_seen_at TEXT,
    delisted_at TEXT,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS etf_daily (
    date TEXT NOT NULL,
    code TEXT NOT NULL,
    open REAL, close REAL, high REAL, low REAL, volume REAL,
    raw_close REAL,
    PRIMARY KEY (date, code)
);
CREATE INDEX IF NOT EXISTS idx_daily_code_date ON etf_daily (code, date);
CREATE TABLE IF NOT EXISTS etf_shares (
    date TEXT NOT NULL,
    code TEXT NOT NULL,
    shares_yi REAL,
    PRIMARY KEY (date, code)
);
CREATE INDEX IF NOT EXISTS idx_shares_code_date ON etf_shares (code, date);
-- 份额跳变甄别结果: method='split' 是折算/合并(份额整倍变、价格反向缩), 'flow' 是真实申赎。
-- 折算在前复权价格上不可见, 只能靠未复权/前复权比值台阶确认, 否则会被当成巨额申购。
CREATE TABLE IF NOT EXISTS etf_share_scale (
    code TEXT NOT NULL,
    date TEXT NOT NULL,
    ratio REAL NOT NULL,
    method TEXT NOT NULL,
    detected_at TEXT,
    PRIMARY KEY (code, date)
);
CREATE INDEX IF NOT EXISTS idx_share_scale_date ON etf_share_scale (date);
CREATE TABLE IF NOT EXISTS trade_calendar (
    date TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS indices (
    code TEXT PRIMARY KEY,
    name TEXT,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS index_daily (
    date TEXT NOT NULL,
    code TEXT NOT NULL,
    open REAL, close REAL, high REAL, low REAL,
    volume REAL, amount_yi REAL, cons_number REAL, pe REAL,
    PRIMARY KEY (date, code)
);
CREATE INDEX IF NOT EXISTS idx_index_daily_code_date ON index_daily (code, date);
CREATE TABLE IF NOT EXISTS api_read_model (
    key TEXT PRIMARY KEY,
    revision TEXT NOT NULL,
    generated_at TEXT NOT NULL,
    payload BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS app_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


_local = threading.local()


def _migrate_etfs(conn: sqlite3.Connection) -> None:
    """兼容已有库：补齐 ETF 生命周期字段；旧库默认全部在册。"""
    columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(etfs)")}
    for name, ddl in (
        ("status", "status TEXT NOT NULL DEFAULT 'active'"),
        ("last_seen_at", "last_seen_at TEXT"),
        ("delisted_at", "delisted_at TEXT"),
    ):
        if name not in columns:
            conn.execute(f"ALTER TABLE etfs ADD COLUMN {ddl}")
    conn.execute(
        "UPDATE etfs SET last_seen_at=updated_at WHERE last_seen_at IS NULL AND updated_at IS NOT NULL"
    )
    conn.commit()


def _migrate_etf_daily(conn: sqlite3.Connection) -> None:
    """兼容已有库：补 raw_close（未复权收盘）；历史数据回填前允许为 NULL。"""
    columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(etf_daily)")}
    if "raw_close" not in columns:
        conn.execute("ALTER TABLE etf_daily ADD COLUMN raw_close REAL")
        conn.commit()


def get_conn() -> sqlite3.Connection:
    """每线程独立连接(WAL 允许读写并发); 共用连接曾被 API 线程池并发使用导致连接损坏。"""
    conn: sqlite3.Connection | None = getattr(_local, "conn", None)
    if conn is None:
        HOME.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=10000")
        conn.executescript(SCHEMA)
        _migrate_etfs(conn)
        _migrate_etf_daily(conn)
        _local.conn = conn
    return conn
