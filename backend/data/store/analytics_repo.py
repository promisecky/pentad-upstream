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
"""


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)


def replace_macro(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with conn:
        conn.executemany(
            """INSERT OR REPLACE INTO fact_macro_daily
            (signal_date, hs300_close, hs300_ma250, hs300_below_ma250, breadth60,
             breadth_threshold, risk_condition, generated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    r["signal_date"],
                    r.get("hs300_close"),
                    r.get("hs300_ma250"),
                    1 if r.get("hs300_below_ma250") else 0,
                    r.get("breadth60"),
                    r.get("breadth_threshold", 0.30),
                    1 if r.get("risk_condition") else 0,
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
