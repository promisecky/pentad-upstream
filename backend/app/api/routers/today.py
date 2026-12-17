"""今日数据 HTTP 适配：section 接口 + 旧聚合接口。

每个 section 的来源和时间语义由 application/queries/today.py 统一给出。
"""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, HTTPException

from app.application.queries import today as today_query
from app.application.queries import today_rebalance as today_rebalance_query

router = APIRouter(prefix="/api/today", tags=["today"])


@router.get("")
def today_snapshot() -> dict[str, Any]:
    """旧聚合接口；新前端使用 /status、/macro、/strategy、/holdings、/rankings。"""
    return today_query.legacy_snapshot()


@router.get("/status")
def today_status() -> dict[str, Any]:
    return today_query.status()


@router.get("/macro")
def today_macro() -> dict[str, Any]:
    return today_query.macro()


@router.get("/strategy")
def today_strategy() -> dict[str, Any]:
    return today_query.strategy()


@router.get("/holdings")
def today_holdings() -> dict[str, Any]:
    return today_query.holdings()


@router.get("/rebalance")
def today_rebalance() -> dict[str, Any]:
    """换仓情况 section：今日模拟/正式换仓或最近一次正式换仓（只读）。"""
    return today_rebalance_query.rebalance()


@router.get("/rankings")
def today_rankings() -> dict[str, Any]:
    return today_query.rankings()


@router.get("/official")
def today_official() -> dict[str, Any]:
    return today_query.official()


@router.get("/segment")
def today_segment() -> dict[str, Any]:
    """最近调仓日 → 最近交易日的只读区间统计。"""
    return today_query.segment()


@router.get("/snapshots")
def snapshots(
    kind: str = "ranking_attack",
    date: Optional[str] = None,  # noqa: UP045
    limit: int = 240,
) -> dict[str, Any]:
    """某一类快照的时间列表（升序）。"""
    try:
        return today_query.snapshot_times(kind, date, limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
