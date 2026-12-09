"""core8 缓冲带的持久化: 每个 5 日换仓节点一条汇总 + 该节点持仓/卖出/评分榜。

与 legacy/daily_review/store.py 分开: 那套是逐日复盘记录(每天独立结算),
这套是带持仓记忆的状态机(持仓在节点间延续), 复盘记录从本表读取当日有效的节点持仓。
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS fitted_core_summary (
    signal_date TEXT PRIMARY KEY,
    next_rebalance TEXT,
    generated_at TEXT,
    rule_version TEXT,
    scored INTEGER,
    min_aum_yi REAL,
    complete INTEGER NOT NULL DEFAULT 1,
    excluded_json TEXT,
    exclusion_basis TEXT
);
CREATE TABLE IF NOT EXISTS fitted_core_pick (
    signal_date TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT,
    core_rank INTEGER NOT NULL,
    core_score REAL NOT NULL,
    held INTEGER NOT NULL DEFAULT 0,
    action TEXT NOT NULL,
    factors_json TEXT,
    pre_rank INTEGER,
    excluded INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (signal_date, code)
);
CREATE TABLE IF NOT EXISTS fitted_core_override (
    signal_date TEXT PRIMARY KEY,
    trigger_date TEXT NOT NULL,
    effective_date TEXT NOT NULL,
    next_rebalance TEXT,
    reason TEXT NOT NULL,
    defense_basket_json TEXT NOT NULL,
    candidates_json TEXT,
    excluded_json TEXT NOT NULL,
    target_json TEXT NOT NULL,
    rule_version TEXT NOT NULL,
    generated_at TEXT
);
CREATE TABLE IF NOT EXISTS fitted_core_override_pick (
    signal_date TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT,
    core_rank INTEGER NOT NULL,
    core_score REAL NOT NULL,
    held INTEGER NOT NULL DEFAULT 0,
    action TEXT NOT NULL,
    excluded INTEGER NOT NULL DEFAULT 0,
    factors_json TEXT,
    pre_rank INTEGER,
    PRIMARY KEY (signal_date, code)
);
"""

PICK_COLUMNS = "signal_date, code, name, core_rank, core_score, held, action, factors_json, pre_rank, excluded"
OVERRIDE_PICK_COLUMNS = (
    "signal_date, code, name, core_rank, core_score, held, action, excluded, factors_json, pre_rank"
)


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    # 因子拆解/预备排名是后加列: 旧库 CREATE IF NOT EXISTS 不会补, 这里兼容升级。
    columns = {row[1] for row in conn.execute("PRAGMA table_info(fitted_core_pick)")}
    if "factors_json" not in columns:
        conn.execute("ALTER TABLE fitted_core_pick ADD COLUMN factors_json TEXT")
    if "pre_rank" not in columns:
        conn.execute("ALTER TABLE fitted_core_pick ADD COLUMN pre_rank INTEGER")
    if "excluded" not in columns:
        conn.execute("ALTER TABLE fitted_core_pick ADD COLUMN excluded INTEGER NOT NULL DEFAULT 0")
    summary_columns = {row[1] for row in conn.execute("PRAGMA table_info(fitted_core_summary)")}
    if "complete" not in summary_columns:
        conn.execute("ALTER TABLE fitted_core_summary ADD COLUMN complete INTEGER NOT NULL DEFAULT 1")
    if "excluded_json" not in summary_columns:
        conn.execute("ALTER TABLE fitted_core_summary ADD COLUMN excluded_json TEXT")
    if "exclusion_basis" not in summary_columns:
        conn.execute("ALTER TABLE fitted_core_summary ADD COLUMN exclusion_basis TEXT")
    override_columns = {row[1] for row in conn.execute("PRAGMA table_info(fitted_core_override)")}
    if "candidates_json" not in override_columns:
        conn.execute("ALTER TABLE fitted_core_override ADD COLUMN candidates_json TEXT")
    conn.commit()


def _decode_pick(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    raw = item.pop("factors_json", None)
    item["factors"] = json.loads(raw) if raw else None
    return item


def replace_node(conn: sqlite3.Connection, summary: dict[str, Any], picks: list[dict[str, Any]]) -> None:
    """整节点覆盖: 重复回填不会残留旧成员。"""
    signal = summary["signal_date"]
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO fitted_core_summary "
            "(signal_date, next_rebalance, generated_at, rule_version, scored, min_aum_yi, complete, "
            "excluded_json, exclusion_basis) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                signal,
                summary.get("next_rebalance"),
                summary.get("generated_at"),
                summary.get("rule_version"),
                summary.get("scored"),
                summary.get("min_aum_yi"),
                1 if summary.get("complete", True) else 0,
                json.dumps(summary["excluded"], ensure_ascii=False) if summary.get("excluded") else None,
                summary.get("exclusion_basis"),
            ),
        )
        conn.execute("DELETE FROM fitted_core_pick WHERE signal_date = ?", (signal,))
        conn.executemany(
            f"INSERT INTO fitted_core_pick ({PICK_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    signal,
                    p["code"],
                    p.get("name"),
                    p["core_rank"],
                    p["core_score"],
                    1 if p.get("held") else 0,
                    p["action"],
                    json.dumps(p["factors"], ensure_ascii=False) if p.get("factors") else None,
                    p.get("pre_rank"),
                    1 if p.get("excluded") else 0,
                )
                for p in picks
            ],
        )


def replace_override(
    conn: sqlite3.Connection,
    summary: dict[str, Any],
    picks: list[dict[str, Any]],
) -> None:
    """整条防御联动强换覆盖写；与 5 日节点表分开，避免污染节点网格。

    `excluded` 是实际卖出的重叠持仓，`candidates` 是当日防御候选池（core 排除集）。
    """
    signal = summary["signal_date"]
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO fitted_core_override "
            "(signal_date, trigger_date, effective_date, next_rebalance, reason, "
            "defense_basket_json, candidates_json, excluded_json, target_json, rule_version, generated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                signal,
                summary.get("trigger_date") or signal,
                summary["effective_date"],
                summary.get("next_rebalance"),
                summary["reason"],
                json.dumps(summary.get("defense_basket") or {}, ensure_ascii=False, sort_keys=True),
                json.dumps(sorted(summary.get("candidates") or []), ensure_ascii=False),
                json.dumps(sorted(summary.get("excluded") or []), ensure_ascii=False),
                json.dumps(summary.get("target") or {}, ensure_ascii=False, sort_keys=True),
                summary["rule_version"],
                summary.get("generated_at"),
            ),
        )
        conn.execute("DELETE FROM fitted_core_override_pick WHERE signal_date = ?", (signal,))
        conn.executemany(
            f"INSERT INTO fitted_core_override_pick ({OVERRIDE_PICK_COLUMNS}) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    signal,
                    p["code"],
                    p.get("name"),
                    p["core_rank"],
                    p["core_score"],
                    1 if p.get("held") else 0,
                    p["action"],
                    1 if p.get("excluded") else 0,
                    json.dumps(p["factors"], ensure_ascii=False) if p.get("factors") else None,
                    p.get("pre_rank"),
                )
                for p in picks
            ],
        )


def _decode_override(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    item["defense_basket"] = json.loads(item.pop("defense_basket_json") or "{}")
    item["candidates"] = json.loads(item.pop("candidates_json") or "[]")
    item["excluded"] = json.loads(item.pop("excluded_json") or "[]")
    item["target"] = json.loads(item.pop("target_json") or "{}")
    return item


def list_overrides(
    conn: sqlite3.Connection,
    start: str | None = None,
    end: str | None = None,
) -> list[dict[str, Any]]:
    sql = "SELECT * FROM fitted_core_override"
    where: list[str] = []
    params: list[Any] = []
    if start:
        where.append("signal_date >= ?")
        params.append(start)
    if end:
        where.append("signal_date <= ?")
        params.append(end)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY signal_date"
    return [_decode_override(row) for row in conn.execute(sql, params)]


def get_override(conn: sqlite3.Connection, signal: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM fitted_core_override WHERE signal_date = ?", (signal,)).fetchone()
    if row is None:
        return None
    data = _decode_override(row)
    picks = [
        _decode_pick(r)
        for r in conn.execute(
            "SELECT * FROM fitted_core_override_pick WHERE signal_date = ? ORDER BY core_rank",
            (signal,),
        )
    ]
    data["holdings"] = [p for p in picks if p["held"]]
    data["sells"] = [p for p in picks if p["action"] == "sell"]
    data["ranked"] = [p for p in picks if p["core_rank"] <= 20]
    data["counts"] = {
        "hold": sum(1 for p in picks if p["action"] == "hold"),
        "buy": sum(1 for p in picks if p["action"] == "buy"),
        "sell": len(data["sells"]),
    }
    return data


def prune_overrides(conn: sqlite3.Connection, start: str, end: str, keep: list[str]) -> int:
    """删除窗口内本次未写入的旧覆盖；与节点 prune 同口径。"""
    params: list[Any] = [start, end]
    sql = "SELECT signal_date FROM fitted_core_override WHERE signal_date >= ? AND signal_date <= ?"
    if keep:
        sql += f" AND signal_date NOT IN ({','.join('?' * len(keep))})"
        params.extend(keep)
    dates = [r["signal_date"] for r in conn.execute(sql, params)]
    with conn:
        for date in dates:
            conn.execute("DELETE FROM fitted_core_override_pick WHERE signal_date = ?", (date,))
            conn.execute("DELETE FROM fitted_core_override WHERE signal_date = ?", (date,))
    return len(dates)


def list_nodes(
    conn: sqlite3.Connection,
    start: str | None = None,
    end: str | None = None,
) -> list[dict[str, Any]]:
    sql = "SELECT * FROM fitted_core_summary"
    where: list[str] = []
    params: list[Any] = []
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


def prune_nodes(conn: sqlite3.Connection, start: str, end: str, keep: list[str]) -> int:
    """删除窗口内本次未写入的旧节点(日历尾部无行情的空节点), 返回删除数。"""
    params: list[Any] = [start, end]
    sql = "SELECT signal_date FROM fitted_core_summary WHERE signal_date >= ? AND signal_date <= ?"
    if keep:
        sql += f" AND signal_date NOT IN ({','.join('?' * len(keep))})"
        params.extend(keep)
    dates = [r["signal_date"] for r in conn.execute(sql, params)]
    with conn:
        for date in dates:
            conn.execute("DELETE FROM fitted_core_pick WHERE signal_date = ?", (date,))
            conn.execute("DELETE FROM fitted_core_summary WHERE signal_date = ?", (date,))
    return len(dates)


def holdings_by_node(
    conn: sqlite3.Connection,
    start: str | None = None,
    end: str | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """{节点日: 该节点持仓(按 core_rank 排序)}: 日度记录按节点延续持仓, 一次查询取全。"""
    sql = (
        "SELECT p.* FROM fitted_core_pick p "
        "JOIN fitted_core_summary s ON s.signal_date = p.signal_date "
        "WHERE p.held = 1"
    )
    params: list[Any] = []
    if start:
        sql += " AND p.signal_date >= ?"
        params.append(start)
    if end:
        sql += " AND p.signal_date <= ?"
        params.append(end)
    sql += " ORDER BY p.signal_date, p.core_rank"
    nodes: dict[str, list[dict[str, Any]]] = {}
    for row in conn.execute(sql, params):
        item = _decode_pick(row)
        nodes.setdefault(item.pop("signal_date"), []).append(item)
    return nodes


def pre_ranks_by_node(
    conn: sqlite3.Connection,
    start: str | None = None,
    end: str | None = None,
) -> dict[str, dict[str, int | None]]:
    """{节点日: {code: T-1 排名}}: 正式口径下与 core_rank 相同, 保留字段兼容旧读法。"""
    sql = "SELECT signal_date, code, pre_rank FROM fitted_core_pick"
    where: list[str] = []
    params: list[Any] = []
    if start:
        where.append("signal_date >= ?")
        params.append(start)
    if end:
        where.append("signal_date <= ?")
        params.append(end)
    if where:
        sql += " WHERE " + " AND ".join(where)
    out: dict[str, dict[str, int | None]] = {}
    for row in conn.execute(sql, params):
        out.setdefault(row["signal_date"], {})[row["code"]] = row["pre_rank"]
    return out


def action_counts(
    conn: sqlite3.Connection,
    start: str | None = None,
    end: str | None = None,
) -> dict[str, dict[str, int]]:
    """{节点日: {hold/buy/sell/rank: 只数}}; 节点收益与换手需要。"""
    sql = "SELECT signal_date, action, COUNT(*) AS n FROM fitted_core_pick"
    where: list[str] = []
    params: list[Any] = []
    if start:
        where.append("signal_date >= ?")
        params.append(start)
    if end:
        where.append("signal_date <= ?")
        params.append(end)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " GROUP BY signal_date, action"
    counts: dict[str, dict[str, int]] = {}
    for row in conn.execute(sql, params):
        counts.setdefault(row["signal_date"], {})[row["action"]] = row["n"]
    return counts


def node_at(conn: sqlite3.Connection, date: str) -> str | None:
    """≤ date 的最近换仓节点: 换仓间隔期内页面继续展示上一个节点的持仓。"""
    row = conn.execute(
        "SELECT signal_date FROM fitted_core_summary WHERE signal_date <= ? ORDER BY signal_date DESC LIMIT 1",
        (date,),
    ).fetchone()
    return row["signal_date"] if row else None


def prev_node(conn: sqlite3.Connection, signal: str) -> str | None:
    """严格早于该节点的上一个节点: 单节点重算要靠它的持仓当状态。"""
    row = conn.execute(
        "SELECT signal_date FROM fitted_core_summary WHERE signal_date < ? ORDER BY signal_date DESC LIMIT 1",
        (signal,),
    ).fetchone()
    return row["signal_date"] if row else None


def node_complete(conn: sqlite3.Connection, signal: str) -> bool:
    """节点是否已完成决策。正式 T-1 口径总是 True；False 只用于旧库兼容。"""
    row = conn.execute("SELECT complete FROM fitted_core_summary WHERE signal_date = ?", (signal,)).fetchone()
    return bool(row and row["complete"])


def get_node(conn: sqlite3.Connection, signal: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM fitted_core_summary WHERE signal_date = ?", (signal,)).fetchone()
    if row is None:
        return None
    picks = [
        _decode_pick(r)
        for r in conn.execute(
            "SELECT * FROM fitted_core_pick WHERE signal_date = ? ORDER BY core_rank",
            (signal,),
        )
    ]
    data = dict(row)
    raw = data.pop("excluded_json", None)
    data["excluded"] = json.loads(raw) if raw else []
    data["holdings"] = [p for p in picks if p["held"]]
    data["sells"] = [p for p in picks if p["action"] == "sell"]
    data["ranked"] = [p for p in picks if p["core_rank"] <= 20]
    data["counts"] = {
        "hold": sum(1 for p in picks if p["action"] == "hold"),
        "buy": sum(1 for p in picks if p["action"] == "buy"),
        "sell": len(data["sells"]),
    }
    return data
