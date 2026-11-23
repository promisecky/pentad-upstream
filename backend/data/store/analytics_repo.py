"""Phase 1 L2 实体表：宏观状态 + 因子快照。

新表只写不切页面；旧 fitted_* 继续服务现有 API，便于对账后逐步切换。
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any

SCHEMA = """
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
    generated_at TEXT
);
CREATE TABLE IF NOT EXISTS factor_core_daily (
    signal_date TEXT NOT NULL,
    code TEXT NOT NULL,
    rank INTEGER NOT NULL,
    score REAL,
    eligible INTEGER NOT NULL DEFAULT 1,
    factors_json TEXT,
    reason_json TEXT,
    source TEXT NOT NULL DEFAULT 'legacy',
    PRIMARY KEY (signal_date, code)
);
CREATE INDEX IF NOT EXISTS idx_factor_core_daily_date ON factor_core_daily (signal_date, rank);
CREATE TABLE IF NOT EXISTS factor_defense_daily (
    signal_date TEXT NOT NULL,
    code TEXT NOT NULL,
    down_capture REAL,
    down_excess REAL,
    beta60 REAL,
    vol60 REAL,
    dd120 REAL,
    amount_yi REAL,
    hard_floor_pass INTEGER NOT NULL,
    defense_score REAL,
    corr_max REAL,
    selected INTEGER NOT NULL DEFAULT 0,
    selection_status TEXT,
    generated_at TEXT,
    PRIMARY KEY (signal_date, code)
);
CREATE INDEX IF NOT EXISTS idx_factor_defense_daily_date ON factor_defense_daily (signal_date, defense_score);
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
    PRIMARY KEY (trade_date, ts)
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


def replace_macro(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with conn:
        conn.executemany(
            """INSERT OR REPLACE INTO fact_macro_daily
            (signal_date, hs300_close, hs300_ma250, hs300_below_ma250, breadth60,
             breadth_threshold, risk_condition, ret1_valid, ret1_up, ret1_down, ret1_flat,
             ret1_up_ratio, ret1_down_ratio, ret1_flat_ratio, median_ret1, generated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    r["signal_date"],
                    r.get("hs300_close"),
                    r.get("hs300_ma250"),
                    1 if r.get("hs300_below_ma250") else 0,
                    r.get("breadth60"),
                    r.get("breadth_threshold", 0.30),
                    1 if r.get("risk_condition") else 0,
                    r.get("ret1_valid"),
                    r.get("ret1_up"),
                    r.get("ret1_down"),
                    r.get("ret1_flat"),
                    r.get("ret1_up_ratio"),
                    r.get("ret1_down_ratio"),
                    r.get("ret1_flat_ratio"),
                    r.get("median_ret1"),
                    r.get("generated_at") or now,
                )
                for r in rows
            ],
        )
    return len(rows)


def get_macro(conn: sqlite3.Connection, signal_date: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM fact_macro_daily WHERE signal_date = ?", (signal_date,)).fetchone()
    return dict(row) if row else None


def list_macro(conn: sqlite3.Connection, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
    sql = "SELECT * FROM fact_macro_daily"
    params: list[Any] = []
    where: list[str] = []
    if start:
        where.append("signal_date >= ?")
        params.append(start)
    if end:
        where.append("signal_date <= ?")
        params.append(end)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY signal_date"
    return [dict(r) for r in conn.execute(sql, params)]


def replace_macro_breadth(conn: sqlite3.Connection, signal_date: str, rows: list[dict[str, Any]]) -> int:
    with conn:
        conn.execute("DELETE FROM fact_macro_breadth WHERE signal_date = ?", (signal_date,))
        conn.executemany(
            """INSERT OR REPLACE INTO fact_macro_breadth
            (signal_date, code, name, theme, group_name, close, ma60, ma59, deviation,
             above, ret1, ret5, ret20, amount_yi, aum_yi)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    signal_date,
                    r["code"],
                    r.get("name"),
                    r.get("theme"),
                    r.get("group"),
                    r.get("close"),
                    r.get("ma60"),
                    r.get("ma59"),
                    r.get("deviation"),
                    1 if r.get("above") else 0,
                    r.get("ret1"),
                    r.get("ret5"),
                    r.get("ret20"),
                    r.get("amount_yi"),
                    r.get("aum_yi"),
                )
                for r in rows
            ],
        )
    return len(rows)


def has_macro_breadth(conn: sqlite3.Connection, signal_date: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM fact_macro_breadth WHERE signal_date = ? LIMIT 1", (signal_date,)
    ).fetchone()
    return row is not None


def list_macro_breadth(conn: sqlite3.Connection, signal_date: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM fact_macro_breadth WHERE signal_date = ? ORDER BY deviation DESC, code",
        (signal_date,),
    )
    return [dict(r) for r in rows]


def insert_macro_intraday(conn: sqlite3.Connection, row: dict[str, Any]) -> None:
    with conn:
        conn.execute(
            """INSERT OR REPLACE INTO fact_macro_intraday
            (trade_date, ts, above, below, valid, breadth60, up, down, flat, median_pct, hs300_price, hs300_pct)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                row["trade_date"],
                row["ts"],
                int(row["above"]),
                int(row["below"]),
                int(row["valid"]),
                row.get("breadth60"),
                row.get("up"),
                row.get("down"),
                row.get("flat"),
                row.get("median_pct"),
                row.get("hs300_price"),
                row.get("hs300_pct"),
            ),
        )


def list_macro_intraday(conn: sqlite3.Connection, trade_date: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM fact_macro_intraday WHERE trade_date = ? ORDER BY ts", (trade_date,)
    )
    return [dict(r) for r in rows]


def replace_core(conn: sqlite3.Connection, signal_date: str, rows: list[dict[str, Any]]) -> int:
    with conn:
        conn.execute("DELETE FROM factor_core_daily WHERE signal_date = ?", (signal_date,))
        conn.executemany(
            """INSERT OR REPLACE INTO factor_core_daily
            (signal_date, code, rank, score, eligible, factors_json, reason_json, source)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    signal_date, r["code"], int(r["rank"]), r.get("score"),
                    1 if r.get("eligible", True) else 0,
                    json.dumps(r.get("factors") or {}, ensure_ascii=False),
                    json.dumps(r.get("reason") or {}, ensure_ascii=False),
                    r.get("source", "legacy"),
                )
                for r in rows
            ],
        )
    return len(rows)


def list_core(conn: sqlite3.Connection, signal_date: str) -> list[dict[str, Any]]:
    out = []
    for r in conn.execute("SELECT * FROM factor_core_daily WHERE signal_date = ? ORDER BY rank", (signal_date,)):
        item = dict(r)
        item["factors"] = json.loads(item.pop("factors_json") or "{}")
        item["reason"] = json.loads(item.pop("reason_json") or "{}")
        out.append(item)
    return out


def replace_defense(conn: sqlite3.Connection, signal_date: str, rows: list[dict[str, Any]]) -> int:
    """一日防御候选整体覆盖；相关性/入选状态也一起落库。"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with conn:
        conn.execute("DELETE FROM factor_defense_daily WHERE signal_date = ?", (signal_date,))
        conn.executemany(
            """INSERT OR REPLACE INTO factor_defense_daily
            (signal_date, code, down_capture, down_excess, beta60, vol60, dd120, amount_yi,
             hard_floor_pass, defense_score, corr_max, selected, selection_status, generated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    signal_date, r["code"], r.get("down_capture"), r.get("down_excess"),
                    r.get("beta60"), r.get("vol60"), r.get("dd120"), r.get("amount_yi"),
                    1 if r.get("hard_floor_pass") else 0, r.get("defense_score"),
                    r.get("corr_max"), 1 if r.get("selected") else 0,
                    r.get("selection_status"), r.get("generated_at") or now,
                )
                for r in rows
            ],
        )
    return len(rows)


def list_defense(conn: sqlite3.Connection, signal_date: str) -> list[dict[str, Any]]:
    sql = "SELECT * FROM factor_defense_daily WHERE signal_date = ? ORDER BY selected DESC, defense_score DESC"
    return [dict(r) for r in conn.execute(sql, (signal_date,))]


def delete_all(conn: sqlite3.Connection) -> None:
    """测试/重建辅助：只清 L2 表，不触碰原始层。"""
    with conn:
        for table in ("factor_core_daily", "factor_defense_daily", "fact_macro_daily"):
            conn.execute(f"DELETE FROM {table}")
