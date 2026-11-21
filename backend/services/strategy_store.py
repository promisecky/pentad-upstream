"""L3 策略实体表：排名、状态、持仓、交易、净值。"""

from __future__ import annotations

import sqlite3
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS strategy_ranking (
    strategy_id TEXT NOT NULL,
    as_of_date TEXT NOT NULL,
    frequency TEXT NOT NULL,
    rank INTEGER NOT NULL,
    code TEXT NOT NULL,
    score REAL,
    source TEXT NOT NULL DEFAULT 'legacy',
    PRIMARY KEY (strategy_id, as_of_date, frequency, rank)
);
CREATE INDEX IF NOT EXISTS idx_strategy_ranking_lookup
    ON strategy_ranking (strategy_id, frequency, as_of_date);
CREATE TABLE IF NOT EXISTS strategy_state (
    strategy_id TEXT NOT NULL,
    date TEXT NOT NULL,
    state TEXT NOT NULL,
    reason TEXT,
    node_date TEXT,
    PRIMARY KEY (strategy_id, date)
);
CREATE TABLE IF NOT EXISTS strategy_holding (
    strategy_id TEXT NOT NULL,
    signal_date TEXT NOT NULL,
    effective_date TEXT,
    code TEXT NOT NULL,
    weight REAL NOT NULL,
    entry_date TEXT,
    exit_date TEXT,
    PRIMARY KEY (strategy_id, signal_date, code)
);
CREATE TABLE IF NOT EXISTS strategy_trade (
    strategy_id TEXT NOT NULL,
    signal_date TEXT NOT NULL,
    trade_date TEXT,
    code TEXT NOT NULL,
    action TEXT NOT NULL,
    weight REAL,
    price REAL,
    reason TEXT,
    PRIMARY KEY (strategy_id, signal_date, trade_date, code, action)
);
CREATE TABLE IF NOT EXISTS strategy_event (
    strategy_id TEXT NOT NULL,
    event_date TEXT NOT NULL,
    event_type TEXT NOT NULL,
    from_state TEXT,
    to_state TEXT,
    node_date TEXT,
    reason TEXT,
    PRIMARY KEY (strategy_id, event_date, event_type)
);
CREATE TABLE IF NOT EXISTS strategy_nav (
    strategy_id TEXT NOT NULL,
    date TEXT NOT NULL,
    nav REAL NOT NULL,
    daily_return REAL,
    drawdown REAL,
    PRIMARY KEY (strategy_id, date)
);
"""


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)


def replace_ranking(
    conn: sqlite3.Connection, strategy_id: str, as_of: str, frequency: str, rows: list[dict[str, Any]]
) -> int:
    with conn:
        conn.execute(
            "DELETE FROM strategy_ranking WHERE strategy_id=? AND as_of_date=? AND frequency=?",
            (strategy_id, as_of, frequency),
        )
        conn.executemany(
            "INSERT OR REPLACE INTO strategy_ranking "
            "(strategy_id, as_of_date, frequency, rank, code, score, source) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (strategy_id, as_of, frequency, r["rank"], r["code"], r.get("score"), r.get("source", "legacy"))
                for r in rows
            ],
        )
    return len(rows)


def list_ranking(conn: sqlite3.Connection, strategy_id: str, as_of: str, frequency: str) -> list[dict[str, Any]]:
    return [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM strategy_ranking WHERE strategy_id=? AND as_of_date=? AND frequency=? ORDER BY rank",
            (strategy_id, as_of, frequency),
        )
    ]


def replace_state(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> int:
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO strategy_state "
            "(strategy_id, date, state, reason, node_date) VALUES (?, ?, ?, ?, ?)",
            [(r["strategy_id"], r["date"], r["state"], r.get("reason"), r.get("node_date")) for r in rows],
        )
    return len(rows)


def latest_state(conn: sqlite3.Connection, strategy_id: str, on_or_before: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM strategy_state WHERE strategy_id=? AND date<=? ORDER BY date DESC LIMIT 1",
        (strategy_id, on_or_before),
    ).fetchone()
    return dict(row) if row else None


def replace_holdings(conn: sqlite3.Connection, strategy_id: str, signal_date: str, rows: list[dict[str, Any]]) -> int:
    with conn:
        conn.execute(
            "DELETE FROM strategy_holding WHERE strategy_id=? AND signal_date=?",
            (strategy_id, signal_date),
        )
        conn.executemany(
            "INSERT OR REPLACE INTO strategy_holding "
            "(strategy_id, signal_date, effective_date, code, weight, entry_date, exit_date) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    strategy_id,
                    signal_date,
                    r.get("effective_date"),
                    r["code"],
                    r["weight"],
                    r.get("entry_date"),
                    r.get("exit_date"),
                )
                for r in rows
            ],
        )
    return len(rows)


def holdings(conn: sqlite3.Connection, strategy_id: str, signal_date: str) -> list[dict[str, Any]]:
    return [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM strategy_holding WHERE strategy_id=? AND signal_date=? ORDER BY weight DESC",
            (strategy_id, signal_date),
        )
    ]


def last_holding_date(conn: sqlite3.Connection, strategy_id: str) -> str | None:
    row = conn.execute(
        "SELECT MAX(signal_date) AS d FROM strategy_holding WHERE strategy_id=?", (strategy_id,)
    ).fetchone()
    return row["d"] if row else None


def replace_trades(conn: sqlite3.Connection, strategy_id: str, signal_date: str, rows: list[dict[str, Any]]) -> int:
    with conn:
        conn.execute(
            "DELETE FROM strategy_trade WHERE strategy_id=? AND signal_date=?",
            (strategy_id, signal_date),
        )
        conn.executemany(
            "INSERT OR REPLACE INTO strategy_trade "
            "(strategy_id, signal_date, trade_date, code, action, weight, price, reason) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    strategy_id,
                    signal_date,
                    r.get("trade_date"),
                    r["code"],
                    r["action"],
                    r.get("weight"),
                    r.get("price"),
                    r.get("reason"),
                )
                for r in rows
            ],
        )
    return len(rows)


def trades(
    conn: sqlite3.Connection, strategy_id: str, start: str | None = None, end: str | None = None
) -> list[dict[str, Any]]:
    sql = "SELECT * FROM strategy_trade WHERE strategy_id=?"
    params: list[Any] = [strategy_id]
    if start:
        sql += " AND signal_date>=?"
        params.append(start)
    if end:
        sql += " AND signal_date<=?"
        params.append(end)
    sql += " ORDER BY signal_date, trade_date, code, action"
    return [dict(r) for r in conn.execute(sql, params)]


def replace_events(conn: sqlite3.Connection, strategy_id: str, rows: list[dict[str, Any]]) -> int:
    with conn:
        conn.execute("DELETE FROM strategy_event WHERE strategy_id=?", (strategy_id,))
        conn.executemany(
            "INSERT OR REPLACE INTO strategy_event "
            "(strategy_id, event_date, event_type, from_state, to_state, node_date, reason) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    strategy_id,
                    r["event_date"],
                    r["event_type"],
                    r.get("from_state"),
                    r.get("to_state"),
                    r.get("node_date"),
                    r.get("reason"),
                )
                for r in rows
            ],
        )
    return len(rows)


def events(
    conn: sqlite3.Connection, strategy_id: str, start: str | None = None, end: str | None = None
) -> list[dict[str, Any]]:
    sql = "SELECT * FROM strategy_event WHERE strategy_id=?"
    params: list[Any] = [strategy_id]
    if start:
        sql += " AND event_date>=?"
        params.append(start)
    if end:
        sql += " AND event_date<=?"
        params.append(end)
    sql += " ORDER BY event_date, event_type"
    return [dict(r) for r in conn.execute(sql, params)]


def replace_nav(conn: sqlite3.Connection, strategy_id: str, rows: list[dict[str, Any]]) -> int:
    with conn:
        conn.execute("DELETE FROM strategy_nav WHERE strategy_id=?", (strategy_id,))
        conn.executemany(
            "INSERT OR REPLACE INTO strategy_nav "
            "(strategy_id, date, nav, daily_return, drawdown) VALUES (?, ?, ?, ?, ?)",
            [(strategy_id, r["date"], r["nav"], r.get("daily_return"), r.get("drawdown")) for r in rows],
        )
    return len(rows)


def nav(
    conn: sqlite3.Connection, strategy_id: str, start: str | None = None, end: str | None = None
) -> list[dict[str, Any]]:
    sql = "SELECT * FROM strategy_nav WHERE strategy_id=?"
    params: list[Any] = [strategy_id]
    if start:
        sql += " AND date>=?"
        params.append(start)
    if end:
        sql += " AND date<=?"
        params.append(end)
    sql += " ORDER BY date"
    return [dict(r) for r in conn.execute(sql, params)]


def stats(
    conn: sqlite3.Connection, strategy_id: str, start: str | None = None, end: str | None = None
) -> dict[str, Any]:
    rows = nav(conn, strategy_id, start, end)
    if not rows:
        return {"strategy_id": strategy_id, "days": 0, "cumulative": None, "max_drawdown": None}
    first, last = rows[0], rows[-1]
    peak = -1e18
    worst = 0.0
    for r in rows:
        peak = max(peak, r["nav"])
        worst = min(worst, r["nav"] / peak - 1)
    return {
        "strategy_id": strategy_id,
        "days": len(rows),
        "cumulative": round(last["nav"] / first["nav"] - 1, 6),
        "max_drawdown": round(worst, 6),
    }


def delete_all(conn: sqlite3.Connection) -> None:
    with conn:
        for table in (
            "strategy_ranking",
            "strategy_state",
            "strategy_holding",
            "strategy_trade",
            "strategy_event",
            "strategy_nav",
        ):
            conn.execute(f"DELETE FROM {table}")
