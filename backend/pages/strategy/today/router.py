"""策略 / 今日：三策略今天、盘中实时与 overview。"""

from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, HTTPException

from domains.contracts import STRATEGIES
from domains.entities import StrategyId
from domains.facts import store as analytics_repo
from domains.marketdata.sources import realtime
from domains.scoring import features
from domains.scoring.core import rebalance
from domains.scoring.core import store as core_store
from domains.shared import cache as read_model
from domains.shared import clock as data_clock
from domains.shared.db import get_conn
from domains.strategy import defense as defense_service
from domains.strategy import store as strategy_store
from pages.strategy.common import (
    _apply_weighted_returns,
    _defense_preview_summary,
    _names,
    _period_start_price,
    _price,
    _strategy_today,
    _today,
)

router = APIRouter(prefix="/api/strategies", tags=["strategies"])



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
    ledger_rows = [
        dict(row)
        for row in conn.execute(
            "SELECT code, action, prev_weight, target_weight, delta_weight, price "
            "FROM strategy_trade_ledger WHERE strategy_id=? AND signal_date=?",
            (sid.value, latest_node),
        )
    ]
    node_by_code = {str(row["code"]): row for row in rows}
    codes = sorted(set(node_by_code) | {str(row["code"]) for row in ledger_rows})
    names = _names(conn, codes)
    trade_date = max((str(row.get("trade_date") or latest_node) for row in rows), default=latest_node)
    prev_date = conn.execute("SELECT MAX(date) FROM etf_daily WHERE date < ?", (trade_date,)).fetchone()[0]
    groups: dict[str, list[dict[str, Any]]] = {"hold": [], "buy": [], "sell": [], "trim": []}

    def plan_item(code: str, action: str, weight: Any, change: dict[str, Any] | None) -> dict[str, Any]:
        close = _price(conn, code, trade_date)
        prev_close = _price(conn, code, prev_date) if prev_date else None
        node_row = node_by_code.get(code, {})
        return {
            "code": code,
            "name": names.get(code),
            "weight": weight,
            "prev_weight": (change or {}).get("prev_weight"),
            "target_weight": (change or {}).get("target_weight"),
            "price": (change or {}).get("price") or node_row.get("price"),
            # 换仓日该标的自身的涨跌，不是策略持有收益；给投资人看“换的是什么、当天怎么走”。
            "day_return": round(close / prev_close - 1, 6) if close and prev_close else None,
        }

    if ledger_rows:
        traded = {str(row["code"]) for row in ledger_rows}
        for row in ledger_rows:
            code = str(row["code"])
            action = str(row["action"])
            target = float(row["target_weight"] or 0.0)
            if action == "buy":
                groups["buy"].append(plan_item(code, "buy", target, row))
            elif target <= 1e-9:
                groups["sell"].append(plan_item(code, "sell", None, row))
            else:
                # 保留但降低权重：防御反波动权重调整会出现“持有但减仓”，不能被藏成 hold。
                groups["trim"].append(plan_item(code, "trim", target, row))
        for row in rows:
            code = str(row["code"])
            if str(row.get("action")) == "hold" and code not in traded:
                groups["hold"].append(plan_item(code, "hold", row.get("weight"), None))
    else:
        for row in rows:
            action = str(row.get("action") or "")
            if action in groups:
                groups[action].append(plan_item(str(row["code"]), action, row.get("weight"), None))
    state = strategy.get("state") or {}
    state_node = state.get("node_date") or state.get("decision_date")
    calendar = features.trading_days(conn)
    effective_date = None
    if latest_node in calendar:
        idx = calendar.index(latest_node)
        effective_date = calendar[idx + 1] if idx + 1 < len(calendar) else None
    return {
        "node_date": latest_node,
        "trade_date": trade_date,
        "effective_date": effective_date,
        "state_node": state_node,
        "pending": bool(state_node and state_node < latest_node),
        "hold": groups["hold"],
        "buy": groups["buy"],
        "sell": groups["sell"],
        "trim": groups["trim"],
    }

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

def _with_clock_fields(
    conn: sqlite3.Connection, payload: dict[str, Any], clock: data_clock.DataClock
) -> dict[str, Any]:
    """在响应边界注入会随请求变化的时钟字段；缓存里不能存这些值。"""
    latest = payload.get("latest_node")
    next_node = payload.get("next_node")
    calendar = features.trading_days(conn) if latest else []
    return {
        **payload,
        "server_now_ms": data_clock.now_ms(),
        "trading_day": clock.trading_day,
        "market_open": bool(clock.trading_day and clock.trading_now),
        "preopen": clock.preopen,
        "node_cycle_day": rebalance.cycle_day(calendar, latest, clock.today) if latest else None,
        "next_node_at_ms": payload.get("next_node_at_ms")
        or (data_clock.at_ms(next_node, 15, 0) if next_node else None),
        "node_cycle_length": payload.get("node_cycle_length") or rebalance.NODE_CYCLE_LENGTH,
    }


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
        return _with_clock_fields(conn, _overview_payload(conn, clock), clock)
    revision = read_model.overview_revision(conn)
    hit = read_model.get(conn, read_model.OVERVIEW_KEY, revision)
    if hit is not None:
        payload = {**hit, "defense_preview": _defense_preview_summary(defense_service.cached_preview(conn))}
        return _with_clock_fields(conn, payload, clock)
    data = _overview_payload(conn, clock)
    cached = {**data, "defense_preview": None}
    read_model.put(conn, read_model.OVERVIEW_KEY, revision, cached)
    return _with_clock_fields(conn, data, clock)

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
    show_day = bool(clock.preopen or (as_of and clock.today == as_of))
    strategies = {
        sid.value: _strategy_today(conn, sid, as_of, today=clock.today, show_day=show_day)
        for sid in StrategyId
    }
    live = False
    quote_as_of = None
    quotes = _live_quotes(conn, clock, strategies)
    if quotes and as_of:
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
        "next_node_at_ms": data_clock.at_ms(next_node, 15, 0) if next_node else None,
        "node_cycle_length": rebalance.NODE_CYCLE_LENGTH,
    }
