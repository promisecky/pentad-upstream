"""core 决策读侧单一入口：把 5 日节点与防御联动强换合并成一条时间轴。

写侧仍是两张事实表：`fitted_core_summary/pick` 只存网格节点，
`fitted_core_override/pick` 只存防御触发日的强换。所有需要“当日 core 决策”
的调用方（账本、回填、日度复盘、API）都应走这里，避免各自再拼一套。
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from services.scoring.core import store as core_store


def _decode_summary(row: dict[str, Any]) -> dict[str, Any]:
    item = dict(row)
    raw = item.pop("excluded_json", None)
    item["excluded"] = json.loads(raw) if raw else []
    return item


def _equal_target(codes: list[str]) -> dict[str, float]:
    if not codes:
        return {}
    weight = round(1 / len(codes), 8)
    return {code: weight for code in codes}


def _picks_by(conn: sqlite3.Connection, table: str) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for row in conn.execute(f"SELECT * FROM {table} ORDER BY signal_date, core_rank"):
        item = core_store._decode_pick(row)
        out.setdefault(item.pop("signal_date"), []).append(item)
    return out


def _decision_from_node(summary: dict[str, Any], picks: list[dict[str, Any]]) -> dict[str, Any]:
    holdings = [p for p in picks if p["held"]]
    return {
        "date": summary["signal_date"],
        "kind": "node",
        "reason": None,
        "node_date": summary["signal_date"],
        "next_rebalance": summary.get("next_rebalance"),
        "rule_version": summary.get("rule_version"),
        "target": _equal_target([p["code"] for p in holdings]),
        "excluded": summary.get("excluded") or [],
        # 节点排除集就是当日防御候选池（v2 起；v1 旧节点为权益篮子，读侧两种都兼容）。
        "defense_candidates": summary.get("excluded") or [],
        "holdings": holdings,
        "picks": picks,
        "sells": [p for p in picks if p["action"] == "sell"],
        "ranked": [p for p in picks if p["core_rank"] <= 20],
    }


def _decision_from_override(summary: dict[str, Any], picks: list[dict[str, Any]]) -> dict[str, Any]:
    holdings = [p for p in picks if p["held"]]
    return {
        "date": summary["signal_date"],
        "kind": "defense_exclusion",
        "reason": summary["reason"],
        "trigger_date": summary.get("trigger_date"),
        "node_date": summary.get("trigger_date") or summary["signal_date"],
        "next_rebalance": summary.get("next_rebalance"),
        "rule_version": summary.get("rule_version"),
        # override 的 target 是强换后的完整权重；节点则是等权。
        "target": {code: float(weight) for code, weight in (summary.get("target") or {}).items()},
        "defense_basket": summary.get("defense_basket") or {},
        "excluded": summary.get("excluded") or [],
        # 触发日排除集是防御候选池；`excluded` 只记录实际卖出的重叠持仓。
        "defense_candidates": summary.get("candidates") or [],
        "holdings": holdings,
        "picks": picks,
        "sells": [p for p in picks if p["action"] == "sell"],
        "ranked": [p for p in picks if p["core_rank"] <= 20],
    }


def decisions(
    conn: sqlite3.Connection,
    start: str | None = None,
    end: str | None = None,
) -> list[dict[str, Any]]:
    """按日期合并节点与强换；同一天两者都存在时以节点为准（触发日==节点不写 override）。"""
    node_picks = _picks_by(conn, "fitted_core_pick")
    override_picks = _picks_by(conn, "fitted_core_override_pick")
    merged: dict[str, dict[str, Any]] = {}
    for summary in core_store.list_overrides(conn, start, end):
        merged[summary["signal_date"]] = _decision_from_override(
            summary, override_picks.get(summary["signal_date"], [])
        )
    for row in core_store.list_nodes(conn, start, end):
        summary = _decode_summary(row)
        merged[summary["signal_date"]] = _decision_from_node(
            summary, node_picks.get(summary["signal_date"], [])
        )
    return [merged[day] for day in sorted(merged)]


def _picks_for(conn: sqlite3.Connection, table: str, day: str) -> list[dict[str, Any]]:
    picks = []
    for row in conn.execute(f"SELECT * FROM {table} WHERE signal_date = ? ORDER BY core_rank", (day,)):
        item = core_store._decode_pick(row)
        item.pop("signal_date", None)
        picks.append(item)
    return picks


def decision_at(conn: sqlite3.Connection, day: str) -> dict[str, Any] | None:
    """<= day 的最近一次 core 决策；只解码该决策日的 pick，不加载全历史。"""
    node = conn.execute(
        "SELECT MAX(signal_date) FROM fitted_core_summary WHERE signal_date <= ?", (day,)
    ).fetchone()[0]
    override = conn.execute(
        "SELECT MAX(signal_date) FROM fitted_core_override WHERE signal_date <= ?", (day,)
    ).fetchone()[0]
    latest = max((value for value in (node, override) if value), default=None)
    if latest is None:
        return None
    # 同一天节点优先，与 decisions() 的合并顺序一致。
    if latest == node:
        rows = core_store.list_nodes(conn, start=latest, end=latest)
        if not rows:
            return None
        return _decision_from_node(_decode_summary(rows[0]), _picks_for(conn, "fitted_core_pick", latest))
    summary = core_store.get_override(conn, latest)
    if summary is None:
        return None
    return _decision_from_override(summary, _picks_for(conn, "fitted_core_override_pick", latest))


def holdings_before(conn: sqlite3.Connection, day: str) -> list[dict[str, Any]]:
    """严格早于 day 的最近一次决策持仓；触发日/节点的状态来源。"""
    rows = decisions(conn, end=day)
    if rows and rows[-1]["date"] >= day:
        rows = rows[:-1]
    return rows[-1]["holdings"] if rows else []


def holdings_by_decision(
    conn: sqlite3.Connection,
    start: str | None = None,
    end: str | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """{决策日: 该决策的持仓}，供日度复盘按日延续。"""
    return {row["date"]: row["holdings"] for row in decisions(conn, start, end)}


def scheduled_nodes(
    conn: sqlite3.Connection,
    start: str | None = None,
    end: str | None = None,
) -> list[dict[str, Any]]:
    """只认 5 日网格的调用方（_core_stale、defense 节点、/nodes 骨架）走这里。"""
    return [_decode_summary(row) for row in core_store.list_nodes(conn, start, end)]


def override_at(conn: sqlite3.Connection, day: str) -> dict[str, Any] | None:
    for row in decisions(conn, start=day, end=day):
        if row["kind"] == "defense_exclusion":
            return row
    return None
