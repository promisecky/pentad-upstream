"""策略 / 策略对比：三策略 + 沪深300。"""

from __future__ import annotations

import sqlite3
from typing import Any, Optional

from fastapi import APIRouter

from domains.entities import StrategyId
from domains.facts import store as analytics_repo
from domains.shared import cache as read_model
from domains.shared.db import get_conn
from domains.strategy import store as strategy_store
from pages.strategy.common import (
    _names,
)
from pipelines.build import ledger as strategy_ledger

router = APIRouter(prefix="/api/strategies", tags=["strategies"])



def _range_stats(values: list[float]) -> dict[str, Any]:
    """区间净值统计：values 已归一到区间起点 1.0。"""
    if not values:
        return {"days": 0, "cumulative": None, "max_drawdown": None}
    peak = values[0]
    worst = 0.0
    for value in values:
        peak = max(peak, value)
        worst = min(worst, value / peak - 1)
    return {
        "days": len(values),
        "cumulative": round(values[-1] - 1, 6),
        "max_drawdown": round(worst, 6),
    }

def _benchmark_nav(conn: sqlite3.Connection, dates: list[str]) -> list[float | None]:
    """沪深300 对齐 dates：每个日期取 ≤ 该日的最近收盘，再归一到区间首个收盘。"""
    if not dates:
        return []
    rows = conn.execute(
        "SELECT date, close FROM index_daily WHERE code='000300' AND date<=? AND close IS NOT NULL ORDER BY date",
        (dates[-1],),
    ).fetchall()
    series = [(str(row["date"])[:10], float(row["close"])) for row in rows]
    out: list[float | None] = []
    index = 0
    last: float | None = None
    base: float | None = None
    for day in dates:
        while index < len(series) and series[index][0] <= day:
            last = series[index][1]
            index += 1
        if last is None:
            out.append(None)
            continue
        base = last if base is None else base
        out.append(round(last / base, 8))
    return out

def _macro_series(conn: sqlite3.Connection, dates: list[str]) -> list[dict[str, Any] | None]:
    """按对比日期轴对齐 fact_macro_daily；缺行返回 null，前端据此画背景带。"""
    if not dates:
        return []
    rows = conn.execute(
        "SELECT signal_date, hs300_close, hs300_ma250, hs300_below_ma250, breadth60, "
        "breadth_threshold, risk_condition FROM fact_macro_daily "
        "WHERE signal_date BETWEEN ? AND ? ORDER BY signal_date",
        (dates[0], dates[-1]),
    ).fetchall()
    by_day = {
        str(row["signal_date"])[:10]: {
            "date": str(row["signal_date"])[:10],
            "hs300_close": row["hs300_close"],
            "hs300_ma250": row["hs300_ma250"],
            "hs300_below_ma250": bool(row["hs300_below_ma250"]),
            "breadth60": row["breadth60"],
            "breadth_threshold": row["breadth_threshold"],
            "risk_condition": bool(row["risk_condition"]),
        }
        for row in rows
    }
    return [by_day.get(day) for day in dates]

def _state_series(conn: sqlite3.Connection, strategy_id: str, dates: list[str]) -> list[dict[str, Any] | None]:
    """每日有效状态：优先读日度账本；没有日度账本时退回节点前向填充。"""
    daily = conn.execute(
        "SELECT date, state, reason, node_date, decision_date FROM strategy_state_daily "
        "WHERE strategy_id=? ORDER BY date",
        (strategy_id,),
    ).fetchall()
    if daily:
        by_day = {str(row["date"])[:10]: dict(row) for row in daily}
        return [by_day.get(day) for day in dates]
    rows = conn.execute(
        "SELECT date, state, reason, node_date FROM strategy_state WHERE strategy_id=? ORDER BY date",
        (strategy_id,),
    ).fetchall()
    out: list[dict[str, Any] | None] = []
    index = 0
    current: dict[str, Any] | None = None
    for day in dates:
        while index < len(rows) and str(rows[index]["date"])[:10] <= day:
            current = dict(rows[index])
            index += 1
        out.append(current)
    return out

def _holding_series(
    conn: sqlite3.Connection, strategy_id: str, dates: list[str]
) -> list[tuple[str | None, list[dict[str, Any]]]]:
    """每日持仓：优先读日度账本（现金日为空）；没有账本时退回节点前向填充。"""
    if strategy_store.state_daily(conn, strategy_id):
        # 用开盘后持仓解释“当天涨跌由哪些持仓造成”；收盘后持仓另在账本接口展示。
        ledger_days = strategy_ledger.daily(conn, strategy_id)
        by_day = {row["date"]: row.get("positions_start", []) for row in ledger_days}
        out: list[tuple[str | None, list[dict[str, Any]]]] = []
        for day in dates:
            rows = by_day.get(day, [])
            signal = str(rows[0]["signal_date"])[:10] if rows and rows[0].get("signal_date") else None
            out.append((signal, rows))
        return out
    rows = conn.execute(
        "SELECT signal_date, code, weight, entry_date FROM strategy_holding "
        "WHERE strategy_id=? ORDER BY signal_date, weight DESC",
        (strategy_id,),
    ).fetchall()
    by_node: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_node.setdefault(str(row["signal_date"])[:10], []).append(dict(row))
    node_dates = sorted(by_node)
    out = []
    index = 0
    current_node: str | None = None
    current: list[dict[str, Any]] = []
    for day in dates:
        while index < len(node_dates) and node_dates[index] <= day:
            current_node = node_dates[index]
            current = by_node[current_node]
            index += 1
        out.append((current_node, current))
    return out

def _close_map(conn: sqlite3.Connection, codes: list[str], start: str, end: str) -> dict[str, dict[str, float]]:
    if not codes:
        return {}
    marks = ",".join("?" * len(codes))
    rows = conn.execute(
        f"SELECT code, date, close FROM etf_daily "
        f"WHERE code IN ({marks}) AND date BETWEEN ? AND ? AND close IS NOT NULL",
        (*codes, start, end),
    ).fetchall()
    out: dict[str, dict[str, float]] = {}
    for row in rows:
        out.setdefault(row["code"], {})[str(row["date"])[:10]] = float(row["close"])
    return out

def _defense_metrics(conn: sqlite3.Connection, node_dates: list[str]) -> dict[tuple[str, str], dict[str, Any]]:
    if not node_dates:
        return {}
    marks = ",".join("?" * len(node_dates))
    rows = conn.execute(
        f"SELECT signal_date, code, defense_score, down_capture, beta60, vol60, corr_max "
        f"FROM factor_defense_daily WHERE signal_date IN ({marks})",
        tuple(node_dates),
    ).fetchall()
    return {
        (str(row["signal_date"])[:10], row["code"]): {
            "score": row["defense_score"],
            "down_capture": row["down_capture"],
            "beta": row["beta60"],
            "vol": row["vol60"],
            "corr_max": row["corr_max"],
        }
        for row in rows
    }

def _compare_days(
    strategy_id: str,
    dates: list[str],
    states: list[dict[str, Any] | None],
    holdings_series: list[tuple[str | None, list[dict[str, Any]]]],
    closes: dict[str, dict[str, float]],
    names: dict[str, str],
    metrics: dict[tuple[str, str], dict[str, Any]],
    prev_date: str | None,
    nav_returns: dict[str, float | None],
) -> list[dict[str, Any]]:
    days: list[dict[str, Any]] = []
    for index, day in enumerate(dates):
        state_row = states[index]
        node_date, holdings = holdings_series[index]
        state = state_row.get("state") if state_row else None
        if state == "cash":
            holdings = []
        previous = dates[index - 1] if index > 0 else prev_date
        rows: list[dict[str, Any]] = []
        num = den = 0.0
        for holding in holdings:
            code = holding["code"]
            pct: float | None = None
            if previous:
                prev_close = closes.get(code, {}).get(previous)
                close = closes.get(code, {}).get(day)
                if prev_close and close:
                    pct = close / prev_close - 1
            row: dict[str, Any] = {
                "code": code,
                "weight": holding["weight"],
                "pct": round(pct, 6) if pct is not None else None,
            }
            if strategy_id == StrategyId.DEFENSE.value:
                # 触发段用触发日的防御指标；node_date 只是锁定节点。
                metric_node = (state_row or {}).get("decision_date") or (state_row or {}).get("node_date") or node_date
                row.update(metrics.get((metric_node or "", code), {}))
            rows.append(row)
            weight = holding.get("weight")
            if weight is not None:
                den += float(weight)
                num += float(weight) * (pct or 0.0)
        days.append(
            {
                "date": day,
                "state": state,
                "state_reason": state_row.get("reason") if state_row else None,
                "node_date": (state_row or {}).get("node_date") or node_date,
                "nav_day_return": nav_returns.get(day),
                "day_return": 0.0 if state == "cash" else (round(num / den, 6) if den else None),
                "holdings": rows,
            }
        )
    return days

@router.get("/compare/meta")
def compare_meta() -> dict[str, Any]:
    """对比缓存探测：只读最新净值日和 app_meta revision，不扫描全量数据。"""
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    read_model.ensure_schema(conn)
    row = conn.execute("SELECT MAX(date) FROM strategy_nav").fetchone()
    as_of = str(row[0])[:10] if row and row[0] else None
    return {"as_of": as_of, "revision": read_model.compare_revision(conn)}

@router.get("/compare")
def compare(
    start: Optional[str] = None,  # noqa: UP045
    end: Optional[str] = None,  # noqa: UP045
) -> dict[str, Any]:
    """三策略 + 沪深300 同轴对比：收盘后读 api_read_model，按区间缓存。"""
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    analytics_repo.ensure_schema(conn)
    read_model.ensure_schema(conn)
    start = start or None
    end = end or None
    revision = read_model.compare_revision(conn)
    key = read_model.compare_key(start, end)
    hit = read_model.get(conn, key, revision)
    if hit is not None:
        return hit
    data = _compare_payload(conn, start, end)
    read_model.put(conn, key, revision, data)
    read_model.prune(conn, read_model.COMPARE_KEY_PREFIX)
    return data

def _compare_payload(
    conn: sqlite3.Connection,
    start: str | None,
    end: str | None,
) -> dict[str, Any]:
    """构建对比响应；只读事实表，不写缓存。"""
    by_strategy: dict[str, dict[str, dict[str, Any]]] = {}
    all_dates: set[str] = set()
    for sid in StrategyId:
        points = strategy_store.nav(conn, sid.value, start, end)
        base = points[0]["nav"] if points else None
        series = {
            str(point["date"])[:10]: {
                **point,
                "nav": round(float(point["nav"]) / base, 8) if base else None,
            }
            for point in points
        }
        by_strategy[sid.value] = series
        all_dates.update(series)
    dates = sorted(all_dates)
    if not dates:
        return {
            "dates": [],
            "as_of": None,
            "macro": [],
            "names": {},
            "strategies": [],
            "benchmark": {"code": "000300", "nav": [], "stats": _range_stats([])},
        }

    prev_row = conn.execute("SELECT MAX(date) FROM etf_daily WHERE date < ?", (dates[0],)).fetchone()
    prev_date = str(prev_row[0])[:10] if prev_row and prev_row[0] else None
    holdings_by_strategy = {sid.value: _holding_series(conn, sid.value, dates) for sid in StrategyId}
    codes = sorted({h["code"] for series in holdings_by_strategy.values() for _, rows in series for h in rows})
    names = _names(conn, codes)
    closes = _close_map(conn, codes, prev_date or dates[0], dates[-1])
    defense_nodes = {
        node for node, _ in holdings_by_strategy[StrategyId.DEFENSE.value] if node is not None
    } | {
        str(row["node_date"])[:10]
        for row in conn.execute(
            "SELECT DISTINCT node_date FROM strategy_state_daily "
            "WHERE strategy_id=? AND node_date IS NOT NULL",
            (StrategyId.DEFENSE.value,),
        )
    }
    defense_metrics = _defense_metrics(conn, sorted(defense_nodes))
    macro = _macro_series(conn, dates)

    strategies = []
    for sid in StrategyId:
        series = by_strategy[sid.value]
        nav_values: list[float | None] = []
        last: float | None = None
        for day in dates:
            if day in series:
                last = series[day]["nav"]
            nav_values.append(last)
        first = next((value for value in nav_values if value is not None), None)
        if first and abs(first - 1.0) > 1e-12:
            nav_values = [None if value is None else round(value / first, 8) for value in nav_values]
        peak: float | None = None
        drawdowns: list[float | None] = []
        for value in nav_values:
            if value is None:
                drawdowns.append(None)
                continue
            peak = value if peak is None else max(peak, value)
            drawdowns.append(round(value / peak - 1, 6))
        valid = [value for value in nav_values if value is not None]
        states = _state_series(conn, sid.value, dates)
        nav_returns = {day: (series.get(day) or {}).get("daily_return") for day in dates}
        strategies.append(
            {
                "strategy_id": sid.value,
                "nav": nav_values,
                "drawdown": drawdowns,
                "stats": _range_stats(valid),
                "state": strategy_store.latest_state(conn, sid.value, end or dates[-1]),
                "events": strategy_store.events(conn, sid.value, start, end),
                "days": _compare_days(
                    sid.value,
                    dates,
                    states,
                    holdings_by_strategy[sid.value],
                    closes,
                    names,
                    defense_metrics,
                    prev_date,
                    nav_returns,
                ),
            }
        )
    benchmark = _benchmark_nav(conn, dates)
    return {
        "dates": dates,
        "as_of": dates[-1],
        "macro": macro,
        "names": names,
        "strategies": strategies,
        "benchmark": {
            "code": "000300",
            "nav": benchmark,
            "stats": _range_stats([value for value in benchmark if value is not None]),
        },
    }
