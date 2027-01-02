"""marketdata 域 schema：L1 原始行情 + 份额流量表。

表名常量（`T_*`）为本域唯一字典；业务 SQL 的常量化按域渐进迁移（新代码必须
引用常量，存量由守卫基线登记、逐步收敛）。
"""

from __future__ import annotations

import sqlite3

# ---- 表名字典 ----
T_ETFS = "etfs"
T_ETF_DAILY = "etf_daily"
T_ETF_SHARES = "etf_shares"
T_ETF_SHARE_SCALE = "etf_share_scale"
T_ETF_ADJUST_EVENT = "etf_adjust_event"
T_ETF_ADJUST_STATE = "etf_adjust_state"
T_INDICES = "indices"
T_INDEX_DAILY = "index_daily"
T_ETF_FLOW_DAILY = "etf_flow_daily"
T_ETF_DEJAVU = "etf_dejavu"
T_HPI_QUADRANT = "hpi_quadrant_log"

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS {T_ETFS} (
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
CREATE TABLE IF NOT EXISTS {T_ETF_DAILY} (
    date TEXT NOT NULL,
    code TEXT NOT NULL,
    open REAL, close REAL, high REAL, low REAL, volume REAL,
    raw_close REAL,
    PRIMARY KEY (date, code)
);
CREATE INDEX IF NOT EXISTS idx_daily_code_date ON {T_ETF_DAILY} (code, date);
CREATE TABLE IF NOT EXISTS {T_ETF_SHARES} (
    date TEXT NOT NULL,
    code TEXT NOT NULL,
    shares_yi REAL,
    PRIMARY KEY (date, code)
);
CREATE INDEX IF NOT EXISTS idx_shares_code_date ON {T_ETF_SHARES} (code, date);
-- 份额跳变甄别结果: method='split' 是折算/合并(份额整倍变、价格反向缩), 'flow' 是真实申赎。
-- 折算在前复权价格上不可见, 只能靠未复权/前复权比值台阶确认, 否则会被当成巨额申购。
CREATE TABLE IF NOT EXISTS {T_ETF_SHARE_SCALE} (
    code TEXT NOT NULL,
    date TEXT NOT NULL,
    ratio REAL NOT NULL,
    method TEXT NOT NULL,
    detected_at TEXT,
    PRIMARY KEY (code, date)
);
CREATE INDEX IF NOT EXISTS idx_share_scale_date ON {T_ETF_SHARE_SCALE} (date);
-- 公司行为/复权事件: qfq 是移动序列, 每次分红/折算都会重算除权日前历史。
-- 事件用仿射变换表达: 除权日前 qfq = factor * qfq_stored + offset (现金分红 offset=-D, 拆分 factor=1/r)。
CREATE TABLE IF NOT EXISTS {T_ETF_ADJUST_EVENT} (
    code TEXT NOT NULL,
    ex_date TEXT NOT NULL,
    kind TEXT NOT NULL,
    factor REAL NOT NULL DEFAULT 1.0,
    offset REAL NOT NULL DEFAULT 0.0,
    source TEXT NOT NULL,
    evidence_json TEXT,
    detected_at TEXT NOT NULL,
    applied_at TEXT,
    applied_factor REAL,
    applied_offset REAL,
    basis_version TEXT,
    note TEXT,
    PRIMARY KEY (code, ex_date)
);
CREATE INDEX IF NOT EXISTS idx_adjust_event_code_date ON {T_ETF_ADJUST_EVENT} (code, ex_date);
CREATE INDEX IF NOT EXISTS idx_adjust_event_date ON {T_ETF_ADJUST_EVENT} (ex_date);
CREATE INDEX IF NOT EXISTS idx_adjust_event_pending ON {T_ETF_ADJUST_EVENT} (applied_at);
-- 每只 ETF 的 qfq 基准是否可信: 只有 source_full_repair/seed/incremental_full_pull 才允许增量套用事件。
CREATE TABLE IF NOT EXISTS {T_ETF_ADJUST_STATE} (
    code TEXT PRIMARY KEY,
    basis_kind TEXT NOT NULL,
    basis_version TEXT NOT NULL,
    basis_at TEXT NOT NULL,
    last_audit_at TEXT,
    last_audit_end TEXT,
    pending_reason TEXT,
    note TEXT
);
CREATE TABLE IF NOT EXISTS {T_INDICES} (
    code TEXT PRIMARY KEY,
    name TEXT,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS {T_INDEX_DAILY} (
    date TEXT NOT NULL,
    code TEXT NOT NULL,
    open REAL, close REAL, high REAL, low REAL,
    volume REAL, amount_yi REAL, cons_number REAL, pe REAL,
    PRIMARY KEY (date, code)
);
CREATE INDEX IF NOT EXISTS idx_index_daily_code_date ON {T_INDEX_DAILY} (code, date);
CREATE TABLE IF NOT EXISTS {T_ETF_FLOW_DAILY} (
    date TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT,
    category TEXT,
    delta_shares_yi REAL NOT NULL,
    price REAL,
    amt_yi REAL NOT NULL,
    split_adj INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (date, code)
);
CREATE INDEX IF NOT EXISTS idx_etf_flow_date ON {T_ETF_FLOW_DAILY} (date);
-- 日内量价路径重复度（dejavu）：每只股票型 ETF 每个交易日一行。
-- ratio=当日连续重演相似对占比(0~1)；f5=过去5日中位数(T-1 因果)；pct_2y=ratio 在自身过去500日的分位。
-- 语义：高分位=同质化羊群流(反弹质量差/底黏)，低分位=异质新钱(赔率高/底脆)。仅描述性仪表，不进门禁。
CREATE TABLE IF NOT EXISTS {T_ETF_DEJAVU} (
    date TEXT NOT NULL,
    code TEXT NOT NULL,
    ratio REAL NOT NULL,
    f5 REAL,
    pct_2y REAL,
    n_min INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'tushare_min',
    generated_at TEXT,
    PRIMARY KEY (date, code)
);
CREATE INDEX IF NOT EXISTS idx_etf_dejavu_code_date ON {T_ETF_DEJAVU} (code, date);
-- HPI 机构共识四象限日志（只记录不决策）：每日三腿（指数/进攻/防御）的位置×共识读数。
-- 信号冻结口径：S1=进攻腿高位共识(off_herd>0.9&off_pos>0.8)；S2=指数低位共识(idx_herd>0.9&idx_pos<0.2)；
-- SPLIT=指数共识且进攻+防御中位共识<0.5（指数齐步走、板块走新路）。
CREATE TABLE IF NOT EXISTS {T_HPI_QUADRANT} (
    date TEXT PRIMARY KEY,
    idx_pos REAL, idx_herd REAL,
    off_pos REAL, off_herd REAL,
    def_pos REAL, def_herd REAL,
    mkt_hf REAL,
    mkt_n INTEGER NOT NULL DEFAULT 0,
    s1 INTEGER NOT NULL DEFAULT 0,
    s2 INTEGER NOT NULL DEFAULT 0,
    split INTEGER NOT NULL DEFAULT 0,
    generated_at TEXT
);
"""


_LEGACY_MIGRATIONS = (
    ("hpi_quadrant_log", "mkt_hf", "ALTER TABLE hpi_quadrant_log ADD COLUMN mkt_hf REAL"),
    ("hpi_quadrant_log", "mkt_n", "ALTER TABLE hpi_quadrant_log ADD COLUMN mkt_n INTEGER NOT NULL DEFAULT 0"),
)


def ensure_schema(conn: sqlite3.Connection) -> None:
    """建立 L1 原始行情与流量表（幂等），并补齐存量库缺列。"""
    conn.executescript(SCHEMA)
    have = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    for table, col, ddl in _LEGACY_MIGRATIONS:
        if table not in have:
            continue
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if col not in cols:
            conn.execute(ddl)
