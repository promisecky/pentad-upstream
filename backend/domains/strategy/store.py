"""L3 策略实体表：排名、状态、持仓、交易、净值、周/月汇总。"""

from __future__ import annotations

import sqlite3
from datetime import datetime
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
    decision_kind TEXT NOT NULL DEFAULT 'node',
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
CREATE TABLE IF NOT EXISTS strategy_state_daily (
    strategy_id TEXT NOT NULL,
    date TEXT NOT NULL,
    state TEXT NOT NULL,
    reason TEXT,
    decision_date TEXT,
    node_date TEXT,
    decision_kind TEXT NOT NULL DEFAULT 'node',
    source TEXT NOT NULL DEFAULT 'ledger',
    PRIMARY KEY (strategy_id, date)
);
CREATE INDEX IF NOT EXISTS idx_strategy_state_daily_lookup
    ON strategy_state_daily (strategy_id, date);
CREATE TABLE IF NOT EXISTS strategy_position_daily (
    strategy_id TEXT NOT NULL,
    date TEXT NOT NULL,
    code TEXT NOT NULL,
    weight REAL NOT NULL,
    entry_date TEXT,
    signal_date TEXT,
    source TEXT NOT NULL DEFAULT 'ledger',
    PRIMARY KEY (strategy_id, date, code)
);
CREATE INDEX IF NOT EXISTS idx_strategy_position_daily_lookup
    ON strategy_position_daily (strategy_id, date);
CREATE TABLE IF NOT EXISTS strategy_trade_ledger (
    strategy_id TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    signal_date TEXT NOT NULL,
    code TEXT NOT NULL,
    action TEXT NOT NULL,
    prev_weight REAL,
    target_weight REAL,
    delta_weight REAL,
    price REAL,
    timing TEXT NOT NULL DEFAULT 'open',
    reason TEXT,
    source TEXT NOT NULL DEFAULT 'ledger',
    PRIMARY KEY (strategy_id, trade_date, code, action)
);
CREATE INDEX IF NOT EXISTS idx_strategy_trade_ledger_lookup
    ON strategy_trade_ledger (strategy_id, trade_date);
CREATE TABLE IF NOT EXISTS strategy_ledger_period (
    strategy_id TEXT NOT NULL,
    group_name TEXT NOT NULL,
    period_key TEXT NOT NULL,
    label TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    state_start TEXT,
    state_end TEXT,
    period_return REAL,
    contribution_sum REAL,
    contribution_gap REAL,
    trade_count INTEGER NOT NULL,
    buy_count INTEGER NOT NULL,
    sell_count INTEGER NOT NULL,
    turnover REAL,
    payload TEXT NOT NULL,
    generated_at TEXT NOT NULL,
    PRIMARY KEY (strategy_id, group_name, period_key)
);
CREATE INDEX IF NOT EXISTS idx_strategy_ledger_period_lookup
    ON strategy_ledger_period (group_name, end_date);
CREATE TABLE IF NOT EXISTS strategy_ledger_period_meta (
    group_name TEXT PRIMARY KEY,
    signature TEXT NOT NULL,
    as_of TEXT,
    generated_at TEXT NOT NULL
);
"""


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    # 兼容已经创建的账本表：timing 用于区分开盘买/收盘卖。
    columns = {row[1] for row in conn.execute("PRAGMA table_info(strategy_trade_ledger)")}
    if "timing" not in columns:
        try:
            conn.execute("ALTER TABLE strategy_trade_ledger ADD COLUMN timing TEXT NOT NULL DEFAULT 'open'")
        except sqlite3.OperationalError as e:
            if "duplicate column" not in str(e).lower():
                raise
    for table in ("strategy_state", "strategy_state_daily"):
        cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        if "decision_kind" not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN decision_kind TEXT NOT NULL DEFAULT 'node'")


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
            "(strategy_id, date, state, reason, node_date, decision_kind) VALUES (?, ?, ?, ?, ?, ?)",
            [
                (
                    r["strategy_id"],
                    r["date"],
                    r["state"],
                    r.get("reason"),
                    r.get("node_date"),
                    r.get("decision_kind", "node"),
                )
                for r in rows
            ],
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


def insert_events(conn: sqlite3.Connection, strategy_id: str, rows: list[dict[str, Any]]) -> int:
    """增量插入事件，不清除历史；调用方负责先删除重叠区间。"""
    if not rows:
        return 0
    with conn:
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
    last = rows[-1]
    peak = -1e18
    worst = 0.0
    for r in rows:
        peak = max(peak, r["nav"])
        worst = min(worst, r["nav"] / peak - 1)
    # 无 start 时 nav 以 1.0 为起点, 累计只能减 1, 不能 last/first 相除(会吞掉首日收益);
    # 指定 start 时是区间视图, 必须相对区间首点归零。
    cumulative = last["nav"] - 1 if start is None else last["nav"] / rows[0]["nav"] - 1
    return {
        "strategy_id": strategy_id,
        "days": len(rows),
        "cumulative": round(cumulative, 6),
        "max_drawdown": round(worst, 6),
    }


def replace_state_daily(conn: sqlite3.Connection, strategy_id: str, rows: list[dict[str, Any]]) -> int:
    """日度有效状态：一个策略一天一行，整段重建，避免节点残留。"""
    with conn:
        conn.execute("DELETE FROM strategy_state_daily WHERE strategy_id=?", (strategy_id,))
        conn.executemany(
            "INSERT OR REPLACE INTO strategy_state_daily "
            "(strategy_id, date, state, reason, decision_date, node_date, decision_kind, source) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    strategy_id,
                    r["date"],
                    r["state"],
                    r.get("reason"),
                    r.get("decision_date"),
                    r.get("node_date"),
                    r.get("decision_kind", "node"),
                    r.get("source", "ledger"),
                )
                for r in rows
            ],
        )
    return len(rows)


def state_daily(
    conn: sqlite3.Connection, strategy_id: str, start: str | None = None, end: str | None = None
) -> list[dict[str, Any]]:
    sql = "SELECT * FROM strategy_state_daily WHERE strategy_id=?"
    params: list[Any] = [strategy_id]
    if start:
        sql += " AND date>=?"
        params.append(start)
    if end:
        sql += " AND date<=?"
        params.append(end)
    sql += " ORDER BY date"
    return [dict(r) for r in conn.execute(sql, params)]


def latest_state_daily(conn: sqlite3.Connection, strategy_id: str, on_or_before: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM strategy_state_daily WHERE strategy_id=? AND date<=? ORDER BY date DESC LIMIT 1",
        (strategy_id, on_or_before),
    ).fetchone()
    return dict(row) if row else None


def replace_positions_daily(conn: sqlite3.Connection, strategy_id: str, rows: list[dict[str, Any]]) -> int:
    """日度实际持仓：rows 必须已经按 date 展开，一天可多行。"""
    with conn:
        conn.execute("DELETE FROM strategy_position_daily WHERE strategy_id=?", (strategy_id,))
        conn.executemany(
            "INSERT OR REPLACE INTO strategy_position_daily "
            "(strategy_id, date, code, weight, entry_date, signal_date, source) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    strategy_id,
                    r["date"],
                    r["code"],
                    r["weight"],
                    r.get("entry_date"),
                    r.get("signal_date"),
                    r.get("source", "ledger"),
                )
                for r in rows
            ],
        )
    return len(rows)


def positions_daily(
    conn: sqlite3.Connection, strategy_id: str, start: str | None = None, end: str | None = None
) -> list[dict[str, Any]]:
    sql = "SELECT * FROM strategy_position_daily WHERE strategy_id=?"
    params: list[Any] = [strategy_id]
    if start:
        sql += " AND date>=?"
        params.append(start)
    if end:
        sql += " AND date<=?"
        params.append(end)
    sql += " ORDER BY date, weight DESC, code"
    return [dict(r) for r in conn.execute(sql, params)]


def positions_on(conn: sqlite3.Connection, strategy_id: str, date: str) -> list[dict[str, Any]]:
    return [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM strategy_position_daily WHERE strategy_id=? AND date=? ORDER BY weight DESC, code",
            (strategy_id, date),
        )
    ]


def positions_start_on(conn: sqlite3.Connection, strategy_id: str, date: str) -> list[dict[str, Any]]:
    """当日开盘后、收盘调仓前的持仓：上一交易日收盘 + 当日开盘成交。

    节点日收盘才换仓；当日收益和贡献应由这份持仓产生，收盘后的新目标
    属于下一交易日。没有上一日时退回当日收盘持仓，避免首日空卡。
    """
    prev = conn.execute(
        "SELECT MAX(date) FROM strategy_position_daily WHERE strategy_id=? AND date<?",
        (strategy_id, date),
    ).fetchone()[0]
    rows = positions_on(conn, strategy_id, prev) if prev else positions_on(conn, strategy_id, date)
    positions = {str(r["code"]): dict(r) for r in rows}
    trades = conn.execute(
        "SELECT code, action, delta_weight, trade_date, signal_date FROM strategy_trade_ledger "
        "WHERE strategy_id=? AND trade_date=? AND timing='open'",
        (strategy_id, date),
    ).fetchall()
    for trade in trades:
        code = str(trade["code"])
        delta = float(trade["delta_weight"] or 0.0)
        row = positions.get(code)
        if trade["action"] == "buy" and delta > 0:
            if row is None:
                positions[code] = {
                    "code": code,
                    "weight": round(delta, 8),
                    "entry_date": trade["trade_date"],
                    "signal_date": trade["signal_date"],
                }
            else:
                row["weight"] = round(float(row["weight"]) + delta, 8)
                row["signal_date"] = trade["signal_date"]
        elif trade["action"] == "sell" and delta < 0 and row is not None:
            weight = round(float(row["weight"]) + delta, 8)
            if weight <= 1e-9:
                positions.pop(code, None)
            else:
                row["weight"] = weight
                row["signal_date"] = trade["signal_date"]
    return sorted(positions.values(), key=lambda r: (-float(r["weight"]), r["code"]))


def latest_position_date(conn: sqlite3.Connection, strategy_id: str) -> str | None:
    row = conn.execute(
        "SELECT MAX(date) AS d FROM strategy_position_daily WHERE strategy_id=?", (strategy_id,)
    ).fetchone()
    return row["d"] if row else None


def replace_trade_ledger(conn: sqlite3.Connection, strategy_id: str, rows: list[dict[str, Any]]) -> int:
    """原子成交流水：只允许 buy/sell，hold 不是成交。"""
    with conn:
        conn.execute("DELETE FROM strategy_trade_ledger WHERE strategy_id=?", (strategy_id,))
        conn.executemany(
            "INSERT OR REPLACE INTO strategy_trade_ledger "
            "(strategy_id, trade_date, signal_date, code, action, prev_weight, target_weight, "
            "delta_weight, price, timing, reason, source) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    strategy_id,
                    r["trade_date"],
                    r["signal_date"],
                    r["code"],
                    r["action"],
                    r.get("prev_weight"),
                    r.get("target_weight"),
                    r.get("delta_weight"),
                    r.get("price"),
                    r.get("timing", "open"),
                    r.get("reason"),
                    r.get("source", "ledger"),
                )
                for r in rows
            ],
        )
    return len(rows)


def trade_ledger(
    conn: sqlite3.Connection, strategy_id: str, start: str | None = None, end: str | None = None
) -> list[dict[str, Any]]:
    sql = "SELECT * FROM strategy_trade_ledger WHERE strategy_id=?"
    params: list[Any] = [strategy_id]
    if start:
        sql += " AND trade_date>=?"
        params.append(start)
    if end:
        sql += " AND trade_date<=?"
        params.append(end)
    sql += " ORDER BY trade_date, code, action"
    return [dict(r) for r in conn.execute(sql, params)]


def delete_strategy_nodes(conn: sqlite3.Connection, strategy_id: str) -> None:
    """只清节点读模型，保留日度账本/净值/周月汇总，供同步期间继续读旧数据。

    全量同步会先重建节点，再重算日度账本；如果一开始把 daily/nav/period 也删掉，
    重建的十几分钟里页面会只剩部分策略，甚至只剩防御。节点表可以清，旧账本先留着，
    最后 replace_* / materialize_periods 再整体替换。
    """
    with conn:
        for table in (
            "strategy_ranking",
            "strategy_state",
            "strategy_holding",
            "strategy_trade",
            "strategy_event",
        ):
            conn.execute(f"DELETE FROM {table} WHERE strategy_id=?", (strategy_id,))


def delete_strategy_range(conn: sqlite3.Connection, strategy_id: str, start: str) -> None:
    """只清 start 及之后的节点读模型，保留更早历史，供增量 defense 重建。"""
    with conn:
        for table, column in (
            ("strategy_ranking", "as_of_date"),
            ("strategy_state", "date"),
            ("strategy_holding", "signal_date"),
            ("strategy_trade", "signal_date"),
            ("strategy_event", "event_date"),
        ):
            conn.execute(
                f"DELETE FROM {table} WHERE strategy_id=? AND {column}>=?",
                (strategy_id, start),
            )


def delete_strategy(conn: sqlite3.Connection, strategy_id: str) -> None:
    """整策略删除: 同步器先清后写, 避免已删除节点/事件残留。"""
    with conn:
        for table in (
            "strategy_ranking",
            "strategy_state",
            "strategy_holding",
            "strategy_trade",
            "strategy_event",
            "strategy_nav",
            "strategy_state_daily",
            "strategy_position_daily",
            "strategy_trade_ledger",
        ):
            conn.execute(f"DELETE FROM {table} WHERE strategy_id=?", (strategy_id,))
        delete_ledger_periods(conn, strategy_id)


def delete_all(conn: sqlite3.Connection) -> None:
    with conn:
        for table in (
            "strategy_ranking",
            "strategy_state",
            "strategy_holding",
            "strategy_trade",
            "strategy_event",
            "strategy_nav",
            "strategy_state_daily",
            "strategy_position_daily",
            "strategy_trade_ledger",
        ):
            conn.execute(f"DELETE FROM {table}")
        delete_ledger_periods(conn)


def ledger_signature(conn: sqlite3.Connection) -> str:
    """账本内容指纹：日度表任一策略发生变化都会换签名，用于周/月汇总失效。"""
    def part(table: str, date_col: str, sum_col: str | None) -> str:
        extra = f", ROUND(SUM({sum_col}), 6)" if sum_col else ""
        rows = conn.execute(
            f"SELECT strategy_id, MAX({date_col}), COUNT(*){extra} FROM {table} "
            "GROUP BY strategy_id ORDER BY strategy_id"
        )
        return ";".join(":".join(str(value) for value in row) for row in rows)

    return "|".join(
        (
            part("strategy_nav", "date", "nav"),
            part("strategy_position_daily", "date", "weight"),
            part("strategy_trade_ledger", "trade_date", "delta_weight"),
            part("strategy_state_daily", "date", None),
        )
    )


def replace_ledger_periods(
    conn: sqlite3.Connection,
    group: str,
    rows: list[dict[str, Any]],
    signature: str,
    as_of: str | None,
) -> int:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with conn:
        conn.execute("DELETE FROM strategy_ledger_period WHERE group_name=?", (group,))
        conn.executemany(
            "INSERT OR REPLACE INTO strategy_ledger_period "
            "(strategy_id, group_name, period_key, label, start_date, end_date, state_start, state_end, "
            "period_return, contribution_sum, contribution_gap, trade_count, buy_count, sell_count, "
            "turnover, payload, generated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    row["strategy_id"],
                    group,
                    row["period_key"],
                    row["label"],
                    row["start_date"],
                    row["end_date"],
                    row.get("state_start"),
                    row.get("state_end"),
                    row.get("period_return"),
                    row.get("contribution_sum"),
                    row.get("contribution_gap"),
                    row["trade_count"],
                    row["buy_count"],
                    row["sell_count"],
                    row.get("turnover"),
                    row["payload"],
                    now,
                )
                for row in rows
            ],
        )
        conn.execute(
            "INSERT OR REPLACE INTO strategy_ledger_period_meta (group_name, signature, as_of, generated_at) "
            "VALUES (?, ?, ?, ?)",
            (group, signature, as_of, now),
        )
    return len(rows)


def ledger_period_rows(
    conn: sqlite3.Connection, group: str, start: str | None = None
) -> list[dict[str, Any]]:
    sql = "SELECT * FROM strategy_ledger_period WHERE group_name=?"
    params: list[Any] = [group]
    if start:
        sql += " AND end_date>=?"
        params.append(start)
    sql += " ORDER BY period_key, strategy_id"
    return [dict(r) for r in conn.execute(sql, params)]


def ledger_period_meta(conn: sqlite3.Connection, group: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT group_name, signature, as_of, generated_at FROM strategy_ledger_period_meta WHERE group_name=?",
        (group,),
    ).fetchone()
    return dict(row) if row else None


def delete_ledger_periods(conn: sqlite3.Connection, strategy_id: str | None = None) -> None:
    with conn:
        if strategy_id is None:
            conn.execute("DELETE FROM strategy_ledger_period")
        else:
            conn.execute("DELETE FROM strategy_ledger_period WHERE strategy_id=?", (strategy_id,))
        conn.execute("DELETE FROM strategy_ledger_period_meta")
