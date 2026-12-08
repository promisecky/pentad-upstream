"""三策略统一 API：只读 L3 实体，不再让页面各自算策略。"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, HTTPException

from data.fetch import realtime
from data.store import analytics_repo
from data.store.database import get_conn
from domain.contracts import STRATEGIES
from domain.entities import StrategyId
from ops import strategy_ledger
from pages.daily.review import defense as defense_service
from services import data_clock, read_model, strategy_store
from services.scoring import features
from services.scoring.core import rebalance
from services.scoring.core import store as core_store

router = APIRouter(prefix="/api/strategies", tags=["strategies"])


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


@router.get("/definitions")
def definitions() -> dict[str, Any]:
    return {
        "strategies": [
            {
                "strategy_id": s.strategy_id.value,
                "label": s.label,
                "rebalance_days": s.rebalance_days,
                "top_n": s.top_n,
                "buffer_rank": s.buffer_rank,
                "evaluation_start": s.evaluation_start,
            }
            for s in STRATEGIES.values()
        ]
    }


@router.get("/macro/latest")
def macro_latest() -> dict[str, Any]:
    conn = get_conn()
    analytics_repo.ensure_schema(conn)
    row = conn.execute("SELECT * FROM fact_macro_daily ORDER BY signal_date DESC LIMIT 1").fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="尚无宏观快照，请先运行分析层回填")
    return dict(row)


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


def _strategy_today(conn: sqlite3.Connection, sid: StrategyId, as_of: str | None) -> dict[str, Any]:
    """as_of 必须由 data_clock 提供；这里不再自行读 MAX(etf_daily)，避免两套时钟。"""
    daily_state = strategy_store.latest_state_daily(conn, sid.value, "9999-12-31")
    if daily_state is not None:
        state = {
            **daily_state,
            # 对页面保留节点口径的 node_date；日度状态另给 decision_date。
            "node_date": daily_state.get("node_date") or daily_state.get("decision_date"),
        }
        holdings = strategy_store.positions_on(conn, sid.value, daily_state["date"])
    else:
        state = strategy_store.latest_state(conn, sid.value, "9999-12-31")
        if state is None:
            raise HTTPException(status_code=404, detail=f"{sid.value} 尚无策略状态")
        holdings = strategy_store.holdings(conn, sid.value, state["date"])
    segment_start = state.get("decision_date") or state.get("node_date") or state["date"]
    enriched = _enrich(conn, holdings)
    node_ranks = _node_ranks(conn, sid, state, [row["code"] for row in enriched])
    enriched = [{**row, "node_rank": node_ranks.get(row["code"])} for row in enriched]
    if sid == StrategyId.DEFENSE:
        # 防御触发段用触发日 basket 的因子；node_date 是锁定的未来节点，不能拿来取指标。
        metric_day = state.get("decision_date") or state.get("node_date") or state["date"]
        enriched = _enrich_defense(conn, metric_day, enriched)
    enriched = _with_returns(conn, as_of, segment_start, enriched)
    nav = strategy_store.nav(conn, sid.value)
    latest_nav = nav[-1] if nav else None
    result = {
        "strategy_id": sid.value,
        "as_of": as_of,
        "state": state,
        "holdings": enriched,
        "segment_start": segment_start,
        "segment_days": _segment_days(conn, segment_start, as_of),
        "day_return": None,
        "node_return": None,
        "latest_nav": latest_nav,
        "nav_as_of": latest_nav["date"] if latest_nav else None,
        "live": False,
    }
    _apply_weighted_returns(result)
    return result


def _strategy_plan_node(
    sid: StrategyId,
    strategy: dict[str, Any],
    latest_node: str | None,
) -> str | None:
    """防御周中触发日不是 core 节点；计划锚定该策略自己的最近决策日。"""
    if sid == StrategyId.DEFENSE:
        state = strategy.get("state") or {}
        decision = state.get("decision_date") or state.get("node_date")
        if decision and (latest_node is None or decision > latest_node):
            return decision
    return latest_node


def _strategy_plan(
    conn: sqlite3.Connection,
    sid: StrategyId,
    latest_node: str | None,
    strategy: dict[str, Any],
) -> dict[str, Any] | None:
    """最近节点的持有/买入/卖出动作；账本尚未推进到该节点时标记 pending。"""
    if not latest_node:
        return None
    rows = strategy_store.trades(conn, sid.value, latest_node, latest_node)
    if not rows:
        return None
    names = _names(conn, sorted({str(row["code"]) for row in rows}))
    groups: dict[str, list[dict[str, Any]]] = {"hold": [], "buy": [], "sell": []}
    for row in rows:
        action = str(row.get("action") or "")
        if action not in groups:
            continue
        groups[action].append(
            {
                "code": str(row["code"]),
                "name": names.get(str(row["code"])),
                "weight": row.get("weight"),
                "price": row.get("price"),
            }
        )
    state = strategy.get("state") or {}
    state_node = state.get("node_date") or state.get("decision_date")
    trade_date = max((str(row.get("trade_date") or latest_node) for row in rows), default=latest_node)
    return {
        "node_date": latest_node,
        "trade_date": trade_date,
        "state_node": state_node,
        "pending": bool(state_node and state_node < latest_node),
        "hold": groups["hold"],
        "buy": groups["buy"],
        "sell": groups["sell"],
    }


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _live_quotes(
    conn: sqlite3.Connection,
    clock: data_clock.DataClock,
    strategies: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """当日现价：仅时钟判定可估算、且行情时间已是当天时才取价。"""
    if not clock.live or not clock.as_of:
        return {}
    codes = sorted({h["code"] for data in strategies.values() for h in data["holdings"]})
    if not codes:
        return {}
    # 首屏总览不能被行情上游拖住；超时回退收盘口径，下一轮轮询再试。
    quotes = realtime.fetch_quotes(codes, timeout=2.0)
    return {
        code: quote
        for code, quote in quotes.items()
        if quote.get("price") and str(quote.get("time") or "").startswith(clock.today)
    }


def _apply_live_returns(
    conn: sqlite3.Connection,
    data: dict[str, Any],
    as_of: str,
    quotes: dict[str, dict[str, Any]],
) -> bool:
    """用当日现价覆盖持仓收益；任一有权重持仓缺价或缺收盘基准则整只策略保持收盘口径。"""
    weighted = [h for h in data["holdings"] if h.get("weight") not in (None, 0)]
    if not weighted:
        return False
    node_date = data["segment_start"]
    for h in weighted:
        if h["code"] not in quotes:
            return False
        if not _price(conn, h["code"], as_of, "close"):
            return False
        if not _period_start_price(conn, h["code"], h.get("entry_date"), node_date):
            return False
    for h in data["holdings"]:
        quote = quotes.get(h["code"])
        if quote is None:
            continue
        price = float(quote["price"])
        # 今日基准必须是最近已结算收盘(as_of)，不能再用 as_of 的前一日，否则会把上一交易日涨跌算两遍。
        base_close = _price(conn, h["code"], as_of, "close")
        start_price = _period_start_price(conn, h["code"], h.get("entry_date"), node_date)
        entry_close = _price(conn, h["code"], h.get("entry_date"), "close")
        h["last_price"] = price
        if base_close:
            h["day_return"] = price / base_close - 1
        if start_price:
            h["node_return"] = price / start_price - 1
        if entry_close:
            h["entry_return"] = price / entry_close - 1
    _apply_weighted_returns(data)
    data["live"] = True
    return True


def _strategy_action(
    sid: StrategyId,
    data: dict[str, Any],
    *,
    as_of: str | None,
    next_node: str | None,
    macro: dict[str, Any] | None,
) -> dict[str, Any]:
    """今日动作提示：只描述当前状态和下一检查点，不预测排名。"""
    state = (data.get("state") or {}).get("state")
    risk = bool((macro or {}).get("risk_condition"))
    plan = data.get("plan") or {}
    pending = bool(plan.get("pending"))
    pending_node = plan.get("node_date")
    pending_moves = bool(plan.get("buy") or plan.get("sell"))
    code, label = "hold", "维持当前持仓"
    if sid == StrategyId.CORE:
        if pending and pending_moves and pending_node:
            code, label = "rebalance_pending", f"执行 {pending_node} 节点调仓"
        else:
            code, label = "hold", "持有至下一节点"
    elif sid == StrategyId.GATED:
        if pending and pending_moves and pending_node:
            code, label = "rebalance_pending", f"执行 {pending_node} 节点调仓"
        elif state == "cash":
            code, label = "cash", "空仓，等待沪深300回到年线上方"
        else:
            code, label = "hold", "执行进攻策略，持有至下一节点"
    elif sid == StrategyId.DEFENSE:
        if pending and pending_moves and pending_node:
            code = "defense_rebalance_pending" if state == "defense" else "rebalance_pending"
            label = f"执行 {pending_node} 防御调仓" if state == "defense" else f"执行 {pending_node} 节点调仓"
        elif state == "defense" and risk:
            code, label = "defense_locked", "防御锁定至下一节点复核"
        elif state == "defense" and not risk:
            code, label = "defense_recover_pending", "风险已解除，下一节点恢复进攻策略"
        elif state != "defense" and risk:
            code, label = "defense_trigger_pending", "收盘风险成立，下一交易日切防御"
        else:
            code, label = "hold", "正常，持有进攻策略"
    return {
        "code": code,
        "label": label,
        "state": state,
        "risk": risk,
        "as_of": as_of,
        "next_check": next_node or as_of,
        "next_node": next_node,
        "position_date": (data.get("state") or {}).get("date"),
        "decision_date": (data.get("state") or {}).get("decision_date"),
    }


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


def _defense_preview_summary(preview: dict[str, Any] | None) -> dict[str, Any] | None:
    """总览只带抽屉需要的摘要；全量候选排名由 /api/dailypick/defense 提供。"""
    if preview is None:
        return None
    return {key: preview.get(key) for key in _DEFENSE_PREVIEW_KEYS}


@router.get("/overview")
def overview() -> dict[str, Any]:
    """三策略今日总览：时钟未落定（盘中/待结算）走现价估算且不缓存，否则读结算缓存。"""
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    analytics_repo.ensure_schema(conn)
    core_store.ensure_schema(conn)
    read_model.ensure_schema(conn)
    clock = data_clock.resolve(conn, today=_today())
    if clock.live or clock.trading_now:
        return _overview_payload(conn, clock)
    revision = read_model.overview_revision(conn)
    hit = read_model.get(conn, read_model.OVERVIEW_KEY, revision)
    if hit is not None:
        hit["defense_preview"] = _defense_preview_summary(defense_service.cached_preview(conn))
        return hit
    data = _overview_payload(conn, clock)
    cached = {**data, "defense_preview": None}
    read_model.put(conn, read_model.OVERVIEW_KEY, revision, cached)
    return data


def _overview_payload(conn: sqlite3.Connection, clock: data_clock.DataClock) -> dict[str, Any]:
    """构建 overview 响应；只读事实表，不写缓存。官方口径日由 data_clock 统一裁定。"""
    as_of = clock.as_of
    macro = None
    if as_of:
        row = conn.execute(
            "SELECT * FROM fact_macro_daily WHERE signal_date<=? ORDER BY signal_date DESC LIMIT 1",
            (as_of,),
        ).fetchone()
        macro = dict(row) if row else None
    latest_node = core_store.node_at(conn, as_of) if as_of else None
    strategies = {sid.value: _strategy_today(conn, sid, as_of) for sid in StrategyId}
    live = False
    quote_as_of = None
    quotes = _live_quotes(conn, clock, strategies)
    if quotes:
        applied = [sid.value for sid in StrategyId if _apply_live_returns(conn, strategies[sid.value], as_of, quotes)]
        if applied:
            live = True
            stamps = [str(q.get("time")) for q in quotes.values() if q.get("time")]
            quote_as_of = max(stamps) if stamps else None
    next_node = None
    if latest_node:
        calendar = features.trading_days(conn)
        next_node = rebalance.next_rebalance(calendar, latest_node)
    for sid in StrategyId:
        plan_node = _strategy_plan_node(sid, strategies[sid.value], latest_node)
        strategies[sid.value]["plan"] = _strategy_plan(conn, sid, plan_node, strategies[sid.value])
        strategies[sid.value]["action"] = _strategy_action(
            sid,
            strategies[sid.value],
            as_of=as_of,
            next_node=next_node,
            macro=macro,
        )
    # 防御预览是辅助信息；/overview 不能被一次 10 秒的防御全量计算拖住。
    # 已有缓存就顺带返回，没有就留给 /api/dailypick/defense 自己算。
    preview = _defense_preview_summary(defense_service.cached_preview(conn))
    return {
        "as_of": as_of,
        "macro": macro,
        "latest_node": latest_node,
        "next_node": next_node,
        "strategies": strategies,
        "defense_preview": preview,
        "live": live,
        "is_trading": live and clock.trading_now,
        "quote_as_of": quote_as_of,
    }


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


def _paginate_periods(data: dict[str, Any], page: int | None, page_size: int | None) -> dict[str, Any]:
    """按展示顺序分页：第 1 页是最新一页；后端仍按时间升序返回，前端反转展示。"""
    periods = data["periods"]
    total = len(periods)
    if not page_size:
        return {**data, "total": total}
    size = min(200, max(1, page_size))
    current = max(1, page or 1)
    end = total - (current - 1) * size
    start = max(0, end - size)
    return {**data, "periods": periods[start:end] if end > 0 else [], "total": total}


@router.get("/ledger")
def ledger_summary(
    group: str = "week",
    start: Optional[str] = None,  # noqa: UP045
    end: Optional[str] = None,  # noqa: UP045
    page: Optional[int] = None,  # noqa: UP045
    page_size: Optional[int] = None,  # noqa: UP045
) -> dict[str, Any]:
    """周/月汇总：从日度账本聚合，三策略按同一周/月键对齐；可按最新优先分页。"""
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    try:
        data = strategy_ledger.summary(conn, group=group, start=start, end=end)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return _paginate_periods(data, page, page_size)


@router.get("/{strategy_id}/ledger")
def ledger(
    strategy_id: str,
    start: Optional[str] = None,  # noqa: UP045
    end: Optional[str] = None,  # noqa: UP045
) -> dict[str, Any]:
    """单策略日度账本 + 决策段；段只是日度行的展示聚合。"""
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    read_model.ensure_schema(conn)
    start = start or None
    end = end or None
    return read_model.get_or_build(
        conn,
        read_model.ledger_key(sid.value, start, end),
        read_model.revision(conn),
        lambda: _ledger_payload(conn, sid, start, end),
        f"{read_model.LEDGER_KEY_PREFIX}:{sid.value}:",
    )


def _ledger_payload(
    conn: sqlite3.Connection,
    sid: StrategyId,
    start: str | None,
    end: str | None,
) -> dict[str, Any]:
    days = strategy_ledger.daily(conn, sid.value, start, end)
    segments = strategy_ledger.segments(conn, sid.value, start, end)
    return {
        "strategy_id": sid.value,
        "as_of": days[-1]["date"] if days else None,
        "days": [
            {
                **day,
                "positions": _enrich(conn, day["positions"]),
                "positions_start": _enrich(conn, day.get("positions_start", [])),
                "trades": _enrich(conn, day["trades"]),
            }
            for day in days
        ],
        "segments": [
            {**segment, "holdings": _enrich(conn, segment["holdings"]), "trades": _enrich(conn, segment["trades"])}
            for segment in segments
        ],
    }


@router.get("/{strategy_id}/segments")
def ledger_segments(
    strategy_id: str,
    start: Optional[str] = None,  # noqa: UP045
    end: Optional[str] = None,  # noqa: UP045
) -> dict[str, Any]:
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    return {"strategy_id": sid.value, "segments": strategy_ledger.segments(conn, sid.value, start, end)}


@router.get("/{strategy_id}/today")
def today(strategy_id: str) -> dict[str, Any]:
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    clock = data_clock.resolve(conn, today=_today())
    return _strategy_today(conn, sid, clock.as_of)


@router.get("/{strategy_id}/state")
def state(strategy_id: str, date: Optional[str] = None) -> dict[str, Any]:  # noqa: UP045
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    day = date or conn.execute("SELECT MAX(date) FROM strategy_state WHERE strategy_id=?", (sid.value,)).fetchone()[0]
    if not day:
        raise HTTPException(status_code=404, detail="尚无策略状态")
    row = strategy_store.latest_state(conn, sid.value, day)
    if row is None:
        raise HTTPException(status_code=404, detail=f"{sid.value} 在 {day} 前没有状态")
    return row


@router.get("/{strategy_id}/holdings")
def holdings(strategy_id: str, date: Optional[str] = None) -> dict[str, Any]:  # noqa: UP045
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    daily_state = strategy_store.latest_state_daily(conn, sid.value, "9999-12-31")
    day = date or (daily_state or {}).get("date") or strategy_store.latest_position_date(conn, sid.value)
    if day and daily_state:
        rows = strategy_store.positions_on(conn, sid.value, day)
        source = "ledger"
    else:
        day = day or strategy_store.last_holding_date(conn, sid.value)
        rows = strategy_store.holdings(conn, sid.value, day) if day else []
        source = "node"
    if not day:
        raise HTTPException(status_code=404, detail="尚无策略持仓")
    enriched = _enrich_defense(conn, day, _enrich(conn, rows)) if sid == StrategyId.DEFENSE else _enrich(conn, rows)
    return {"strategy_id": sid.value, "date": day, "signal_date": day, "source": source, "holdings": enriched}


def _trade_counts(conn: sqlite3.Connection, strategy_id: str, day: str) -> dict[str, int]:
    counts = {"hold": 0, "buy": 0, "sell": 0}
    for row in conn.execute(
        "SELECT action, COUNT(*) AS n FROM strategy_trade WHERE strategy_id=? AND signal_date=? GROUP BY action",
        (strategy_id, day),
    ):
        if row["action"] in counts:
            counts[row["action"]] = int(row["n"])
    return counts


@router.get("/{strategy_id}/nodes")
def nodes(
    strategy_id: str,
    start: Optional[str] = None,  # noqa: UP045
    end: Optional[str] = None,  # noqa: UP045
) -> dict[str, Any]:
    """策略节点列表：以 strategy_state 为骨架，现金节点也必须返回。"""
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    read_model.ensure_schema(conn)
    start = start or None
    end = end or None
    return read_model.get_or_build(
        conn,
        read_model.nodes_key(sid.value, start, end),
        read_model.revision(conn),
        lambda: _nodes_payload(conn, sid, start, end),
        f"{read_model.NODES_KEY_PREFIX}:{sid.value}:",
    )


def _nodes_payload(
    conn: sqlite3.Connection,
    sid: StrategyId,
    start: str | None,
    end: str | None,
) -> dict[str, Any]:
    sql = "SELECT DISTINCT date FROM strategy_state WHERE strategy_id=?"
    params: list[Any] = [sid.value]
    if start:
        sql += " AND date>=?"
        params.append(start)
    if end:
        sql += " AND date<=?"
        params.append(end)
    sql += " ORDER BY date"
    dates = [r["date"] for r in conn.execute(sql, params)]
    defense_events = strategy_store.events(conn, StrategyId.DEFENSE.value) if sid == StrategyId.DEFENSE else []
    as_of = conn.execute("SELECT MAX(date) FROM etf_daily").fetchone()[0]
    out = []
    for index, day in enumerate(dates):
        state = strategy_store.latest_state(conn, sid.value, day)
        rows = strategy_store.holdings(conn, sid.value, day)
        nxt = dates[index + 1] if index + 1 < len(dates) else None
        ongoing = nxt is None
        # 最新一段还没在 strategy_state 里出现下一节点: 收益算到最新行情日，页面上标“持有中”。
        segment_end = nxt or as_of
        if sid == StrategyId.DEFENSE and nxt:
            trig = next(
                (e for e in defense_events if e["event_type"] == "defense_trigger" and day < e["event_date"] < nxt),
                None,
            )
            if trig:
                segment_end = trig["event_date"]
                ongoing = False
        enriched = _enrich_defense(conn, day, _enrich(conn, rows)) if sid == StrategyId.DEFENSE else _enrich(conn, rows)
        if sid == StrategyId.DEFENSE and enriched:
            enriched = _attach_defense_period(conn, enriched, day, segment_end, ongoing)
        if state and state["state"] == "cash":
            node_return: float | None = 0.0
        elif enriched and segment_end:
            node_return = _segment_return(conn, enriched, day, segment_end)
        else:
            node_return = None
        out.append(
            {
                "signal_date": day,
                "state": state,
                "next_node": nxt,
                "ongoing": ongoing,
                "return": node_return,
                "return_end": segment_end if not ongoing and segment_end != nxt else None,
                "nav_start": _nav_value(conn, sid.value, day),
                "nav_end": _nav_value(conn, sid.value, segment_end),
                "top10_return": _top10_return(conn, day, day, segment_end) if segment_end else None,
                "hs300_return": _index_return(conn, day, segment_end) if segment_end else None,
                "holdings": enriched,
                "counts": _trade_counts(conn, sid.value, day),
            }
        )
    return {"strategy_id": sid.value, "nodes": list(reversed(out))}


@router.get("/{strategy_id}/events")
def events(
    strategy_id: str,
    start: Optional[str] = None,  # noqa: UP045
    end: Optional[str] = None,  # noqa: UP045
) -> dict[str, Any]:
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    rows = strategy_store.events(conn, sid.value, start, end)
    for event in rows:
        if event["event_type"] == "defense_trigger" and event.get("node_date"):
            holdings = strategy_store.holdings(conn, StrategyId.DEFENSE.value, event["node_date"])
            event["return"] = _weighted_return(conn, holdings, event["event_date"], event["node_date"])
            event["return_end"] = event["node_date"]
            event["nav_start"] = _nav_value(conn, sid.value, event["event_date"])
            event["nav_end"] = _nav_value(conn, sid.value, event["node_date"])
            macro = conn.execute(
                "SELECT breadth60, breadth_threshold, hs300_below_ma250, risk_condition "
                "FROM fact_macro_daily WHERE signal_date=?",
                (event["event_date"],),
            ).fetchone()
            if macro:
                event["breadth60"] = macro["breadth60"]
                event["breadth_threshold"] = macro["breadth_threshold"]
                event["hs300_below_ma250"] = bool(macro["hs300_below_ma250"])
                event["risk_condition"] = bool(macro["risk_condition"])
            pool = conn.execute(
                "SELECT COUNT(*), SUM(CASE WHEN selection_status <> 'MA60 水下' THEN 1 ELSE 0 END) "
                "FROM factor_defense_daily WHERE signal_date=?",
                (event["event_date"],),
            ).fetchone()
            if pool and pool[0]:
                event["candidate_count"] = int(pool[0])
                event["ma60_above"] = int(pool[1] or 0)
            prev_node = conn.execute(
                "SELECT MAX(signal_date) FROM fitted_core_summary WHERE signal_date <= ?",
                (event["event_date"],),
            ).fetchone()[0]
            if prev_node:
                event["top10_return"] = _top10_return(conn, prev_node, event["event_date"], event["node_date"])
            event["hs300_return"] = _index_return(conn, event["event_date"], event["node_date"])
    return {"strategy_id": sid.value, "events": rows}


@router.get("/{strategy_id}/trades")
def trades(
    strategy_id: str,
    start: Optional[str] = None,  # noqa: UP045
    end: Optional[str] = None,  # noqa: UP045
) -> dict[str, Any]:
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    return {"strategy_id": sid.value, "trades": _enrich(conn, strategy_store.trades(conn, sid.value, start, end))}


@router.get("/{strategy_id}/nav")
def nav(
    strategy_id: str,
    start: Optional[str] = None,  # noqa: UP045
    end: Optional[str] = None,  # noqa: UP045
) -> dict[str, Any]:
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    points = strategy_store.nav(conn, sid.value, start, end)
    return {"strategy_id": sid.value, "points": points, "stats": strategy_store.stats(conn, sid.value, start, end)}


@router.get("/{strategy_id}/ranking")
def ranking(
    strategy_id: str,
    date: Optional[str] = None,  # noqa: UP045
    frequency: str = "weekly",
) -> dict[str, Any]:
    sid = _validate(strategy_id)
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    day = (
        date
        or conn.execute(
            "SELECT MAX(as_of_date) FROM strategy_ranking WHERE strategy_id=? AND frequency=?",
            (sid.value, frequency),
        ).fetchone()[0]
    )
    if not day:
        raise HTTPException(status_code=404, detail="尚无排名")
    return {
        "strategy_id": sid.value,
        "as_of_date": day,
        "frequency": frequency,
        "rows": _enrich(conn, strategy_store.list_ranking(conn, sid.value, day, frequency)),
    }
