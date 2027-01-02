"""macro 域 schema：L2 宏观事实四表 + 盘中采样表（表名字典 + DDL + 旧库列迁移）。"""

from __future__ import annotations

import sqlite3

# ---- 表名字典 ----
T_FACT_MACRO_DAILY = "fact_macro_daily"
T_FACT_MACRO_BREADTH = "fact_macro_breadth"
T_FACT_MACRO_SPLIT_DAILY = "fact_macro_split_daily"
T_FACT_MACRO_SPLIT_EVENT = "fact_macro_split_event"
T_FACT_MACRO_INTRADAY = "fact_macro_intraday"
T_FACT_MACRO_HPI = "fact_macro_hpi_daily"

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS fact_macro_daily (
    signal_date TEXT PRIMARY KEY,
    hs300_close REAL,
    hs300_ma250 REAL,
    hs300_below_ma250 INTEGER NOT NULL,
    breadth60 REAL,
    breadth_threshold REAL NOT NULL,
    risk_condition INTEGER NOT NULL,
    ret1_valid INTEGER,
    ret1_up INTEGER,
    ret1_down INTEGER,
    ret1_flat INTEGER,
    ret1_up_ratio REAL,
    ret1_down_ratio REAL,
    ret1_flat_ratio REAL,
    median_ret1 REAL,
    up_ratio_ma10 REAL,
    hs300_vol20 REAL,
    theme_share_growth20 REAL,
    generated_at TEXT
);
CREATE TABLE IF NOT EXISTS fact_macro_breadth (
    signal_date TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT,
    theme TEXT,
    group_name TEXT,
    close REAL,
    ma60 REAL,
    ma59 REAL,
    deviation REAL,
    above INTEGER NOT NULL,
    ret1 REAL,
    ret5 REAL,
    ret20 REAL,
    amount_yi REAL,
    aum_yi REAL,
    PRIMARY KEY (signal_date, code)
);
CREATE INDEX IF NOT EXISTS idx_fact_macro_breadth_date ON fact_macro_breadth (signal_date, above);
-- 客观份额拆分日度事实：仅由 etf_share_scale(method='split', ratio>1) 聚合，不含分类/策略判断。
-- trade_date 为拆分发生交易日（份额表日期）；20d 列是截至该交易日滚动 20 个交易日的口径。
CREATE TABLE IF NOT EXISTS fact_macro_split_daily (
    trade_date TEXT PRIMARY KEY,
    split_event_count INTEGER NOT NULL DEFAULT 0,
    split_etf_count INTEGER NOT NULL DEFAULT 0,
    split_ratio_sum REAL NOT NULL DEFAULT 0,
    split_ratio_max REAL,
    split_event_count_20d INTEGER NOT NULL DEFAULT 0,
    split_etf_count_20d INTEGER NOT NULL DEFAULT 0,
    split_ratio_sum_20d REAL NOT NULL DEFAULT 0,
    split_ratio_max_20d REAL,
    generated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fact_macro_split_event (
    trade_date TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT,
    ratio REAL NOT NULL,
    detected_at TEXT,
    PRIMARY KEY (trade_date, code)
);
CREATE INDEX IF NOT EXISTS idx_fact_macro_split_event_date
    ON fact_macro_split_event (trade_date);
CREATE TABLE IF NOT EXISTS fact_macro_intraday (
    trade_date TEXT NOT NULL,
    ts TEXT NOT NULL,
    above INTEGER NOT NULL,
    below INTEGER NOT NULL,
    valid INTEGER NOT NULL,
    breadth60 REAL,
    up INTEGER,
    down INTEGER,
    flat INTEGER,
    median_pct REAL,
    hs300_price REAL,
    hs300_pct REAL,
    up_ratio_ma10 REAL,
    hs300_vol20 REAL,
    theme_share_growth20 REAL,
    PRIMARY KEY (trade_date, ts)
);
-- 机构共识四象限日度事实（只记录不决策）：三腿（指数510300/进攻159915/防御510880）的
-- 位置×共识读数 + 冻结信号位（S1 派发簇/S2 吸筹簇/SPLIT 结构分裂）+ 全市场共识份额。
-- 输入仅 etf_dejavu.pct_2y 与 etf_daily 收盘（120 日区间分位），纯表计算不联网；
-- 唯一写者 RefreshMacroHpi（19:10 任务链），macro NumPy 重建不触碰本表。
CREATE TABLE IF NOT EXISTS {T_FACT_MACRO_HPI} (
    date TEXT PRIMARY KEY,
    idx_pos REAL,
    idx_herd REAL,
    off_pos REAL,
    off_herd REAL,
    def_pos REAL,
    def_herd REAL,
    mkt_hf REAL,
    mkt_n INTEGER NOT NULL DEFAULT 0,
    s1 INTEGER NOT NULL DEFAULT 0,
    s2 INTEGER NOT NULL DEFAULT 0,
    split INTEGER NOT NULL DEFAULT 0,
    generated_at TEXT
);
"""


_MACRO_DAILY_MIGRATIONS = {
    "ret1_valid": "INTEGER",
    "ret1_up": "INTEGER",
    "ret1_down": "INTEGER",
    "ret1_flat": "INTEGER",
    "ret1_up_ratio": "REAL",
    "ret1_down_ratio": "REAL",
    "ret1_flat_ratio": "REAL",
    "median_ret1": "REAL",
    "up_ratio_ma10": "REAL",
    "hs300_vol20": "REAL",
    "theme_share_growth20": "REAL",
}

_MACRO_INTRADAY_MIGRATIONS = {
    "up_ratio_ma10": "REAL",
    "hs300_vol20": "REAL",
    "theme_share_growth20": "REAL",
}


def _ensure_columns(conn: sqlite3.Connection, table: str, columns: dict[str, str]) -> None:
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
    with conn:
        for name, ddl in columns.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    _ensure_columns(conn, "fact_macro_daily", _MACRO_DAILY_MIGRATIONS)
    _ensure_columns(conn, "fact_macro_intraday", _MACRO_INTRADAY_MIGRATIONS)
    # 旧过渡版本曾把策略乘数写进宏观事实；严格事实/策略分离后移除该列。
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(fact_macro_daily)")}
    if "theme_risk_multiplier" in columns:
        try:
            with conn:
                conn.execute("ALTER TABLE fact_macro_daily DROP COLUMN theme_risk_multiplier")
        except sqlite3.OperationalError:
            pass
    # 一次性迁移：HPI 象限日志原寄居 marketdata 域（hpi_quadrant_log），
    # 属市场级 L2 事实，迁入 macro 域 fact_macro_hpi_daily 后删除旧表。
    old_cols = {row["name"] for row in conn.execute("PRAGMA table_info(hpi_quadrant_log)")}
    if "date" in old_cols:  # 旧表存在（无论列代际）即迁移并删除
        has_mkt = "mkt_hf" in old_cols
        with conn:
            conn.execute(
                f"INSERT OR IGNORE INTO {T_FACT_MACRO_HPI} "
                "(date, idx_pos, idx_herd, off_pos, off_herd, def_pos, def_herd, "
                " mkt_hf, mkt_n, s1, s2, split, generated_at) "
                f"SELECT date, idx_pos, idx_herd, off_pos, off_herd, def_pos, def_herd, "
                f"       {'mkt_hf' if has_mkt else 'NULL'}, "
                f"       {'mkt_n' if has_mkt else '0'}, "
                "       s1, s2, split, generated_at FROM hpi_quadrant_log")
            conn.execute("DROP TABLE hpi_quadrant_log")


