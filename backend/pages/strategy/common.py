"""策略读取公共件：参数校验、名称补齐、区间收益、节点排名。"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any

from fastapi import HTTPException

from domains.entities import StrategyId
from domains.facts import store as analytics_repo
from domains.strategy import store as strategy_store

_DEFENSE_PREVIEW_KEYS = (
    "as_of",
    "risk",
    "breadth60",
    "threshold",
    "entry",
    "exit",
    "hs300_below_ma250",
    "corr_cap",
    "equity_weight",
    "treasury",
    "picks",
    "candidate_count",
    "ma60_filter",
    "ma60_above",
    "note",
)

def _validate(strategy_id: str) -> StrategyId:
    try:
        return StrategyId(strategy_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=f"未知策略 {strategy_id}") from e

def _names(conn: sqlite3.Connection, codes: list[str]) -> dict[str, str]:
    if not codes:
        return {}
    marks = ",".join("?" * len(codes))
    return {r["code"]: r["name"] for r in conn.execute(f"SELECT code, name FROM etfs WHERE code IN ({marks})", codes)}

def _enrich(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    names = _names(conn, sorted({r["code"] for r in rows}))
    return [{**r, "name": names.get(r["code"])} for r in rows]

def _enrich_defense(conn: sqlite3.Connection, signal_date: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """防御持仓补齐 factor_defense_daily 的原始指标，页面不需要再读静态 JSON。"""
    metrics = {r["code"]: r for r in analytics_repo.list_defense(conn, signal_date)}
    out = []
    for row in rows:
        m = metrics.get(row["code"], {})
        status = m.get("selection_status")
        extra = (
            {
                "down_capture": m.get("down_capture"),
                "down_excess": m.get("down_excess"),
                "beta": m.get("beta60"),
                "vol": m.get("vol60"),
                "dd120": m.get("dd120"),
                "amount_yi": m.get("amount_yi"),
                "score": m.get("defense_score"),
                "corr_max": m.get("corr_max"),
                "selected": bool(m.get("selected")),
                "selection_status": status,
                "hard_floor_pass": bool(m.get("hard_floor_pass")),
                "ma60_ok": (status != "MA60 水下") if status else None,
            }
            if m
            else {}
        )
        out.append({**row, **extra})
    return out

def _weighted_return(conn: sqlite3.Connection, rows: list[dict[str, Any]], start: str, end: str) -> float | None:
    num = den = 0.0
    for row in rows:
        got = conn.execute(
            "SELECT close FROM etf_daily WHERE code=? AND date IN (?, ?) ORDER BY date",
            (row["code"], start, end),
        ).fetchall()
        if len(got) == 2 and got[0][0] and got[1][0] and row.get("weight") is not None:
            num += float(row["weight"]) * (got[1][0] / got[0][0] - 1)
            den += float(row["weight"])
    return round(num / den, 6) if den else None

def _nav_value(conn: sqlite3.Connection, strategy_id: str, day: str | None) -> float | None:
    """该策略在 day 收盘后的账本净值; 用来在节点行上展示这一段起点/终点。"""
    if not day:
        return None
    row = conn.execute(
        "SELECT nav FROM strategy_nav WHERE strategy_id=? AND date<=? ORDER BY date DESC LIMIT 1",
        (strategy_id, day),
    ).fetchone()
    return round(float(row["nav"]), 8) if row and row["nav"] is not None else None

def _index_return(conn: sqlite3.Connection, start: str, end: str) -> float | None:
    got = conn.execute(
        "SELECT close FROM index_daily WHERE code='000300' AND date IN (?, ?) ORDER BY date",
        (start, end),
    ).fetchall()
    if len(got) == 2 and got[0][0] and got[1][0]:
        return round(float(got[1][0]) / float(got[0][0]) - 1, 6)
    return None

def _top10_return(conn: sqlite3.Connection, node_date: str, start: str, end: str) -> float | None:
    codes = [
        r["code"]
        for r in conn.execute(
            "SELECT code FROM fitted_core_pick WHERE signal_date=? AND core_rank<=10 ORDER BY core_rank",
            (node_date,),
        )
    ]
    if not codes:
        return None
    rows = [{"code": c, "weight": 1 / len(codes)} for c in codes]
    return _weighted_return(conn, rows, start, end)

def _price(conn: sqlite3.Connection, code: str, day: str | None, field: str = "close") -> float | None:
    if not day or field not in ("open", "close"):
        return None
    row = conn.execute(f"SELECT {field} FROM etf_daily WHERE code=? AND date=?", (code, day)).fetchone()
    value = row[0] if row else None
    return float(value) if value is not None else None

def _period_start_price(
    conn: sqlite3.Connection,
    code: str,
    entry_date: str | None,
    node_date: str,
) -> float | None:
    """本段收益起点：节点后新买入按成交日开盘，节点前已持有按节点收盘。"""
    if entry_date and entry_date > node_date:
        return _price(conn, code, entry_date, "open")
    return _price(conn, code, node_date, "close")

def _with_returns(
    conn: sqlite3.Connection,
    as_of: str,
    node_date: str,
    rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """补最新价/今日/本段收益；决策日收盘再平衡，起点按节点/买入日收盘。"""
    prev = conn.execute("SELECT MAX(date) FROM etf_daily WHERE date < ?", (as_of,)).fetchone()[0]
    out = []
    for row in rows:
        code = row["code"]
        entry_date = row.get("entry_date") or row.get("effective_date") or node_date
        last_close = _price(conn, code, as_of, "close")
        prev_close = _price(conn, code, prev, "close") if prev else None
        start_price = _period_start_price(conn, code, entry_date, node_date)
        entry_close = _price(conn, code, entry_date, "close")
        out.append(
            {
                **row,
                "entry_date": entry_date,
                "last_price": last_close,
                "day_return": (last_close / prev_close - 1) if last_close and prev_close else None,
                "node_return": (last_close / start_price - 1) if last_close and start_price else None,
                "entry_return": (last_close / entry_close - 1) if last_close and entry_close else None,
            }
        )
    return out

def _segment_days(conn: sqlite3.Connection, start: str | None, end: str | None) -> int:
    """本段起点后已经走过的交易日数；起点当天收盘建仓记为 0。"""
    if not start or not end or end <= start:
        return 0
    row = conn.execute(
        "SELECT COUNT(*) FROM trade_calendar WHERE date > ? AND date <= ?",
        (start, end),
    ).fetchone()
    return int(row[0]) if row else 0

def _segment_return(
    conn: sqlite3.Connection,
    rows: list[dict[str, Any]],
    node_date: str,
    end_date: str,
) -> float | None:
    """节点段收益：与今日页“本段”同口径（新买入开盘起算、继续持有节点收盘起算）。"""
    num = den = 0.0
    for row in rows:
        weight = row.get("weight")
        if weight is None:
            continue
        code = row["code"]
        entry_date = row.get("entry_date")
        start = _period_start_price(conn, code, entry_date, node_date)
        end = _price(conn, code, end_date, "close")
        if start and end:
            num += float(weight) * (end / start - 1)
            den += float(weight)
    return round(num / den, 6) if den else None

def _defense_node_ranks(conn: sqlite3.Connection, day: str, codes: list[str]) -> dict[str, int]:
    """防御节点排名：优先 live ranking，缺失时按 factor_defense_daily 分数兜底。"""
    wanted = set(codes)
    rows = conn.execute(
        "SELECT code, rank FROM strategy_ranking "
        "WHERE strategy_id=? AND frequency='weekly' AND as_of_date=? ORDER BY rank",
        (StrategyId.DEFENSE.value, day),
    ).fetchall()
    ranks = {str(row["code"]): int(row["rank"]) for row in rows if str(row["code"]) in wanted}
    if ranks:
        return ranks
    rows = conn.execute(
        "SELECT code FROM factor_defense_daily "
        "WHERE signal_date=? AND defense_score IS NOT NULL ORDER BY defense_score DESC",
        (day,),
    ).fetchall()
    return {str(row["code"]): index for index, row in enumerate(rows, 1) if str(row["code"]) in wanted}

def _attach_defense_period(
    conn: sqlite3.Connection,
    rows: list[dict[str, Any]],
    node_date: str,
    end_date: str | None,
    ongoing: bool,
) -> list[dict[str, Any]]:
    """补齐防御持仓的节点排名、买卖价、区间收益和动作，口径与段收益一致。"""
    ranks = _defense_node_ranks(conn, node_date, [row["code"] for row in rows])
    out = []
    for row in rows:
        code = row["code"]
        entry_date = row.get("entry_date") or node_date
        start = _period_start_price(conn, code, entry_date, node_date)
        end = _price(conn, code, end_date, "close") if end_date else None
        out.append(
            {
                **row,
                "node_rank": ranks.get(code),
                "entry_price": _price(conn, code, entry_date, "close"),
                "exit_price": None if ongoing else end,
                "exit_date": None if ongoing else end_date,
                "node_return": (end / start - 1) if start and end else None,
                "mark_price": end if ongoing else None,
                "mark_date": end_date if ongoing else None,
                "action": "buy" if entry_date >= node_date else "hold",
            }
        )
    return out

def _node_ranks(
    conn: sqlite3.Connection,
    sid: StrategyId,
    state: dict[str, Any],
    codes: list[str],
) -> dict[str, int]:
    """当前持仓在买入节点的排名：core 用节点 pick，防御用节点防御排名。"""
    wanted = set(codes)
    day = state.get("decision_date") or state.get("node_date") or state["date"]
    if sid == StrategyId.DEFENSE and state.get("state") == "defense":
        # 周中触发时 decision_date=触发日，node_date=锁定的下一个节点；
        # 排名必须用真正买入的触发日，不能用锁定节点。
        node = state.get("decision_date") or state.get("node_date") or day
        rows = conn.execute(
            "SELECT code, rank FROM strategy_ranking "
            "WHERE strategy_id=? AND frequency='weekly' AND as_of_date=? ORDER BY rank",
            (StrategyId.DEFENSE.value, node),
        ).fetchall()
        if rows:
            return {str(row["code"]): int(row["rank"]) for row in rows if row["code"] in wanted}
        fallback = conn.execute(
            "SELECT code FROM factor_defense_daily "
            "WHERE signal_date=? AND defense_score IS NOT NULL ORDER BY defense_score DESC",
            (node,),
        ).fetchall()
        return {str(row["code"]): index for index, row in enumerate(fallback, 1) if row["code"] in wanted}
    rows = conn.execute(
        "SELECT code, core_rank AS rank FROM fitted_core_pick WHERE signal_date=? AND held=1",
        (day,),
    ).fetchall()
    return {str(row["code"]): int(row["rank"]) for row in rows if row["code"] in wanted}

def _apply_weighted_returns(data: dict[str, Any]) -> None:
    """按持仓权重汇总今日/本段收益，并让贡献之和严格等于组合收益。"""
    holdings = data["holdings"]
    total_weight = 0.0
    weighted_day = weighted_node = 0.0
    for h in holdings:
        weight = h.get("weight")
        if weight is None:
            continue
        if h.get("day_return") is not None:
            weighted_day += weight * h["day_return"]
        if h.get("node_return") is not None:
            weighted_node += weight * h["node_return"]
        total_weight += weight
    cash = data["state"]["state"] == "cash"
    data["day_return"] = round(weighted_day / total_weight, 6) if total_weight else (0.0 if cash else None)
    data["node_return"] = round(weighted_node / total_weight, 6) if total_weight else (0.0 if cash else None)
    for h in holdings:
        h["day_contribution"] = (
            round(h["weight"] / total_weight * h["day_return"], 6)
            if total_weight and h.get("weight") is not None and h.get("day_return") is not None
            else None
        )

def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")

def _state_holdings(
    conn: sqlite3.Connection,
    sid: StrategyId,
    state: dict[str, Any],
    rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    enriched = _enrich(conn, rows)
    node_ranks = _node_ranks(conn, sid, state, [row["code"] for row in enriched])
    enriched = [{**row, "node_rank": node_ranks.get(row["code"])} for row in enriched]
    if sid == StrategyId.DEFENSE:
        # 防御触发段用触发日 basket 的因子；node_date 是锁定的未来节点，不能拿来取指标。
        metric_day = state.get("decision_date") or state.get("node_date") or state["date"]
        enriched = _enrich_defense(conn, metric_day, enriched)
    return enriched


def _position_key(rows: list[dict[str, Any]]) -> list[tuple[str, float]]:
    return sorted(
        (str(row["code"]), round(float(row["weight"]), 8))
        for row in rows
        if row.get("weight") is not None
    )


def _strategy_today(
    conn: sqlite3.Connection,
    sid: StrategyId,
    as_of: str | None,
    today: str | None = None,
    show_day: bool | None = None,
) -> dict[str, Any]:
    """as_of 必须由 data_clock 提供；这里不再自行读 MAX(etf_daily)，避免两套时钟。

    `holdings` 是收盘后账本持仓（下一交易日的目标）；若 `show_day` 为真
    （as_of 正是今天，或已收盘到下一交易日 09:30 前），另给
    `today_holdings` = 该交易日盘中持仓（收盘调仓前），让“今日”收益和
    贡献与当天真正持有的标的对齐，收盘后的新目标只在操作卡里展示。
    """
    latest_state = strategy_store.latest_state(conn, sid.value, "9999-12-31")
    daily_state = strategy_store.latest_state_daily(conn, sid.value, "9999-12-31")
    start_rows: list[dict[str, Any]] | None = None
    if daily_state is not None:
        state = {
            **daily_state,
            # 对页面保留节点口径的 node_date；日度状态另给 decision_date。
            "node_date": daily_state.get("node_date") or daily_state.get("decision_date"),
        }
        holdings = strategy_store.positions_on(conn, sid.value, daily_state["date"])
        want_day = (today == daily_state["date"]) if show_day is None else show_day
        if want_day:
            start_rows = strategy_store.positions_start_on(conn, sid.value, daily_state["date"])
    else:
        if latest_state is None:
            raise HTTPException(status_code=404, detail=f"{sid.value} 尚无策略状态")
        state = latest_state
        holdings = strategy_store.holdings(conn, sid.value, state["date"])
    # 收盘后持仓是“下一交易日目标”，节点口径要用最新策略节点（如 12-10），
    # 不能拿当日仍在生效的旧节点（12-03）算 node_rank/防御指标。
    target_state = latest_state or state
    latest_node = target_state.get("node_date") or target_state.get("decision_date")
    segment_start = state.get("decision_date") or state.get("node_date") or state["date"]
    effective_as_of = as_of or state["date"]
    enriched = _with_returns(
        conn, effective_as_of, segment_start, _state_holdings(conn, sid, target_state, holdings)
    )
    nav = strategy_store.nav(conn, sid.value)
    latest_nav = nav[-1] if nav else None
    result: dict[str, Any] = {
        "strategy_id": sid.value,
        "as_of": effective_as_of,
        "state": state,
        "latest_node": latest_node,
        "holdings": enriched,
        "segment_start": segment_start,
        "segment_days": _segment_days(conn, segment_start, effective_as_of),
        "day_return": None,
        "node_return": None,
        "today_holdings": None,
        "today_day_return": None,
        "today_node_return": None,
        "latest_nav": latest_nav,
        "nav_as_of": latest_nav["date"] if latest_nav else None,
        "live": False,
    }
    _apply_weighted_returns(result)
    if start_rows is not None:
        start = _with_returns(
            conn, effective_as_of, segment_start, _state_holdings(conn, sid, state, start_rows)
        )
        if _position_key(start) != _position_key(enriched):
            today_result: dict[str, Any] = {"holdings": start, "state": state}
            _apply_weighted_returns(today_result)
            result["today_holdings"] = today_result["holdings"]
            result["today_day_return"] = today_result["day_return"]
            result["today_node_return"] = today_result["node_return"]
    return result

def _defense_preview_summary(preview: dict[str, Any] | None) -> dict[str, Any] | None:
    """总览只带抽屉需要的摘要；全量候选排名由 /api/dailypick/defense 提供。"""
    if preview is None:
        return None
    return {key: preview.get(key) for key in _DEFENSE_PREVIEW_KEYS}
