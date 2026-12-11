"""策略 / 今日：/api/dailypick 只读端点（日度记录、盘中预演、防御篮子、core 节点）。"""

from __future__ import annotations

from datetime import datetime
from datetime import time as dtime
from typing import Any, Optional

from fastapi import APIRouter, HTTPException

from domains.contracts import display_rule_version
from domains.scoring import features
from domains.scoring.core import rebalance
from domains.scoring.core import store as core_store
from domains.shared.db import get_conn
from domains.strategy import defense
from domains.strategy import store as strategy_store
from legacy.daily_review import store
from pages.strategy.today.live import context, preview
from pages.strategy.today.screen import cache

router = APIRouter(prefix="/api/dailypick", tags=["dailypick"])

CLOSE_AT = dtime(15, 0)

# 15:00 前的最后一次盘中快照就是本轮口径；15:00 后不再改写，账本落库后以账本为准。
_CLOSE_ROUND: dict[str, Any] = {"date": None, "data": None}


def _now() -> datetime:
    return datetime.now()


def _is_node_day(conn: Any, day: str) -> bool:
    calendar = features.trading_days(conn)
    return day in calendar and rebalance.should_rebalance(calendar, day)


def _live_phase(now: datetime | None = None) -> str:
    """15:00 后盘中预演即本轮锁定口径；按响应时刻判定，不受 60 秒/10 分钟缓存影响。"""
    return "intraday" if (now or _now()).time() < CLOSE_AT else "close"


@router.get("/days")
def days(start: Optional[str] = None, end: Optional[str] = None) -> list[dict[str, Any]]:  # noqa: UP045
    conn = get_conn()
    store.ensure_schema(conn)
    return store.list_day_headers(conn, start, end)

@router.get("/days/{signal_date}")
def day_detail(signal_date: str) -> dict[str, Any]:
    conn = get_conn()
    store.ensure_schema(conn)
    data = store.get_day(conn, signal_date)
    if data is None:
        raise HTTPException(status_code=404, detail=f"{signal_date} 尚无日度记录, 请先运行重算")
    return data

@router.get("/days/{signal_date}/screen")
def day_screen(signal_date: str) -> dict[str, Any]:
    """筛选漏斗 + 全量排名: 逐级展示当日 ETF 如何在每一级被筛掉, 以及评分明细。"""
    conn = get_conn()
    store.ensure_schema(conn)
    core_store.ensure_schema(conn)
    try:
        return cache.build_cached(conn, signal_date)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

def _closed_today(conn: Any) -> dict[str, Any] | None:
    """今日已有收盘记录时返回它(带 live=False 标记), 盘中预演让位正式记录。"""
    today = datetime.now().strftime("%Y-%m-%d")
    existing = store.get_day(conn, today)
    if existing is not None and (existing.get("scored") or 0) > 0:
        return {**existing, "live": False, "reason": "今日已有收盘记录"}
    return None

@router.get("/live")
def live_day() -> dict[str, Any]:
    """今日盘中预演(轻量): 目标持仓 + 当前持仓 + 元信息; 实时现价合成今日K线, 不落库。"""
    conn = get_conn()
    store.ensure_schema(conn)
    core_store.ensure_schema(conn)
    closed = _closed_today(conn)
    if closed is not None:
        return closed
    return {**preview.build_picks(conn, datetime.now().strftime("%Y-%m-%d")), "phase": _live_phase()}

@router.get("/live/ranking")
def live_ranking() -> dict[str, Any]:
    """今日全量实时排名(约 3MB): 与收盘筛选同构, 10 分钟一批; 收盘后让位正式快照。"""
    conn = get_conn()
    store.ensure_schema(conn)
    core_store.ensure_schema(conn)
    closed = _closed_today(conn)
    if closed is not None:
        return closed
    return {**preview.build_ranking(conn, datetime.now().strftime("%Y-%m-%d")), "phase": _live_phase()}

@router.post("/live/refresh")
def live_refresh() -> dict[str, Any]:
    """手动刷新改为后台任务: 立即返回 running, 前端轮询 status，不阻塞请求。"""
    conn = get_conn()
    store.ensure_schema(conn)
    core_store.ensure_schema(conn)
    closed = _closed_today(conn)
    if closed is not None:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return {
            "state": "done",
            "started_at": now,
            "finished_at": now,
            "refreshed_at": now,
            "ranking_rows": 0,
            "error": None,
        }
    return preview.refresh_async()

@router.get("/live/refresh/status")
def live_refresh_status() -> dict[str, Any]:
    """后台全量刷新的状态: running/done/failed + refreshed_at。"""
    return preview.refresh_status()

def _previous_trading_day(conn: Any, day: str | None) -> str | None:
    if not day:
        return None
    row = conn.execute(
        "SELECT date FROM trade_calendar WHERE date < ? ORDER BY date DESC LIMIT 1",
        (str(day)[:10],),
    ).fetchone()
    return row["date"] if row else None


def _defense_round(
    conn: Any,
    basket: dict[str, Any],
    today: str,
    state: dict[str, Any],
    on_node: bool,
) -> dict[str, Any] | None:
    """本轮防御换仓清单：目标篮子 vs 账本持仓。

    防御中只在节点日再平衡，周中持有到下一节点；正常期当天风险成立即为触发日，
    账本没有防御持仓，目标全部计入买入。
    """
    if not basket.get("risk") or not basket.get("picks"):
        return None
    if state.get("state") == "defense":
        if not on_node:
            return None
        holdings = strategy_store.positions_on(conn, "defense", str(state.get("date")))
        if not holdings:
            return None
        codes = [str(h["code"]) for h in holdings]
        names = {
            str(row["code"]): row["name"]
            for row in conn.execute(
                f"SELECT code, name FROM etfs WHERE code IN ({','.join('?' * len(codes))})",
                codes,
            )
        }
        actions = defense.round_actions(
            basket["picks"],
            [{**h, "name": names.get(str(h["code"]))} for h in holdings],
        )
        return {"trade_date": today, "data_as_of": basket.get("as_of"), "trigger": False, **actions}
    actions = defense.round_actions(basket["picks"], [])
    return {"trade_date": today, "data_as_of": basket.get("as_of"), "trigger": True, **actions}


def _today_defense(conn: Any) -> dict[str, Any]:
    """今日防御篮子 + 本轮换仓清单：盘中预估 → 15:00 锁定 → 账本落库后交还账本。"""
    now = _now()
    today = now.strftime("%Y-%m-%d")
    basket = defense.build_cached(conn)
    state = strategy_store.latest_state_daily(conn, "defense", today) or {}
    booked = bool(strategy_store.trades(conn, "defense", today, today))
    phase = "booked" if booked else ("intraday" if now.time() < CLOSE_AT else "close")
    stored = _CLOSE_ROUND["data"] if _CLOSE_ROUND.get("date") == today else None
    if stored is not None and phase in ("close", "booked"):
        return {**basket, "round": {**stored, "phase": phase}}
    round_plan = _defense_round(conn, basket, today, state, _is_node_day(conn, today))
    if round_plan is not None:
        _CLOSE_ROUND.update(date=today, data=round_plan)
        round_plan = {**round_plan, "phase": phase}
    return {**basket, "round": round_plan}


def _defense_prev_ranks(conn: Any, as_of: str | None) -> tuple[dict[str, int], bool]:
    """前一交易日的全量防御排名 + 排名是否可用。"""
    prev = _previous_trading_day(conn, as_of)
    if not prev:
        return {}, False
    try:
        basket = defense.build_at_cached(conn, prev, with_ma60=True)
        ranks = {
            str(row["code"]): int(row["rank"])
            for row in basket.get("ranking", [])
            if row.get("rank") is not None
        }
        return ranks, bool(ranks)
    except Exception:  # noqa: BLE001 - 展示字段，失败时前端显示 —
        return {}, False


@router.get("/defense")
def defense_preview(date: Optional[str] = None) -> dict[str, Any]:  # noqa: UP045
    """动态防御篮子只读预览：风险状态 + top3 + 国债；不执行交易。

    今日视图额外带 round（本轮目标 vs 账本持仓的买卖清单），15:00 后锁定为当日口径；
    传 date 时按该日截面重建，只使用 date 及以前的数据；交易记录页展开历史防御节点时使用。
    """
    conn = get_conn()
    data = defense.build_at(conn, date, with_ma60=True) if date else _today_defense(conn)
    prev_ranks, prev_available = ({}, False) if date else _defense_prev_ranks(conn, data.get("as_of"))
    ranking = data.get("ranking") or []
    # 只装饰返回副本：build_cached 的进程内缓存不能带入前一交易日排名。
    data = {**data, "prev_rank_available": prev_available}
    if ranking:
        data["ranking"] = [{**row, "prev_rank": prev_ranks.get(str(row.get("code")))} for row in ranking]
    return data

@router.get("/defense/history")
def defense_history() -> dict[str, Any]:
    """breadth60 历史序列，供走势图标记动态防御区间。"""
    return defense.build_history(get_conn())

@router.get("/core")
def core_snapshot(date: Optional[str] = None) -> dict[str, Any]:  # noqa: UP045
    """该日所属的换仓节点: 间隔期内沿用上一节点持仓, 不按当日排名重排。"""
    conn = get_conn()
    core_store.ensure_schema(conn)
    target = date or datetime.now().strftime("%Y-%m-%d")
    signal = core_store.node_at(conn, target)
    data = core_store.get_node(conn, signal) if signal else None
    if data is None:
        raise HTTPException(status_code=404, detail="尚无 进攻策略换仓节点, 请先执行「回填换仓节点」")
    closes = context.node_closes(conn, data.get("signal_date"), [p["code"] for p in data["holdings"]])
    holdings = [{**p, "node_close": closes.get(p["code"])} for p in data["holdings"]]
    return {
        **data,
        "rule_version": display_rule_version(data.get("rule_version")),
        "holdings": holdings,
        "requested_date": target,
        "held_codes": [p["code"] for p in holdings],
    }
