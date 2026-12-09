"""数据任务 / legacy 日度重建：/api/dailypick 的写入与旧明细端点。"""

from __future__ import annotations

import contextlib
from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from domains.scoring.core import store as core_store
from domains.shared.background import ProgressFn, TaskBusy, TaskRunner, WorkFn
from domains.shared.db import get_conn
from legacy.daily_review import attribution, store
from legacy.dailypick import nodes
from pages.strategy.today.screen import cache
from pipelines.build import core_nodes as core_backfill
from pipelines.build import daily_records as build
from pipelines.build import strategy_sync

router = APIRouter(prefix="/api/dailypick", tags=["dailypick"])
_TASKS = TaskRunner()
RECORDS = "records"
CORE = "core"


class RebuildRequest(BaseModel):
    start_date: Optional[str] = None  # noqa: UP045
    end_date: Optional[str] = None  # noqa: UP045

@router.get("/attribution")
def daily_attribution(
    start: Optional[str] = None,  # noqa: UP045
    end: Optional[str] = None,  # noqa: UP045
) -> dict[str, Any]:
    conn = get_conn()
    store.ensure_schema(conn)
    return attribution.build(conn, start, end)

def _warm_latest_screen() -> None:
    """重算会换掉 generated_at, 落盘筛选快照随之失效; 收尾顺手预热, 页面左卡打开即出。"""
    with contextlib.suppress(Exception):  # 预热只影响首屏速度, 失败留给页面首次打开时重算
        cache.warm(get_conn())

def _sync_strategy_layer(conn: Any) -> dict[str, Any]:
    """手动重建后同步 L2 宏观 + L3 策略，避免策略页仍旧读到迁移快照。"""
    return strategy_sync.sync_all(conn)

def _records_work(req: RebuildRequest) -> WorkFn:
    """日度记录重算: 连接必须在后台线程内取(每线程一条 SQLite 连接)。"""

    def work(progress: ProgressFn) -> dict[str, Any]:
        conn = get_conn()
        result = build.rebuild(
            conn,
            start_date=req.start_date or build.DEFAULT_START,
            end_date=req.end_date or datetime.now().strftime("%Y-%m-%d"),
            on_progress=progress,
        )
        result["strategy"] = _sync_strategy_layer(conn)
        return result

    return work

def _core_work(req: RebuildRequest) -> WorkFn:
    """换仓节点回填: 同上, 连接在后台线程内取。"""

    def work(progress: ProgressFn) -> dict[str, Any]:
        conn = get_conn()
        result = core_backfill.rebuild(
            conn,
            start=req.start_date,
            end=req.end_date or datetime.now().strftime("%Y-%m-%d"),
            on_progress=progress,
        )
        result["strategy"] = _sync_strategy_layer(conn)
        return result

    return work

@router.post("/rebuild")
def rebuild(req: RebuildRequest) -> dict[str, Any]:
    try:
        return _TASKS.start(RECORDS, _records_work(req), on_finished=_warm_latest_screen)
    except TaskBusy as error:
        raise HTTPException(status_code=409, detail="日度记录正在重算") from error

@router.get("/status")
def rebuild_status() -> dict[str, Any]:
    return _TASKS.status(RECORDS)

@router.get("/nodes")
def node_list(
    start: Optional[str] = None,  # noqa: UP045
    end: Optional[str] = None,  # noqa: UP045
) -> list[dict[str, Any]]:
    """换仓节点列表: 每个节点的持仓、买卖计数与持有到下一节点的等权收益。"""
    conn = get_conn()
    core_store.ensure_schema(conn)
    return nodes.list_nodes(conn, start, end)

@router.get("/nodes/{signal}")
def node_detail(signal: str) -> dict[str, Any]:
    """单节点明细: 持仓/卖出/评分前 20 的当日价与区间收益。"""
    conn = get_conn()
    core_store.ensure_schema(conn)
    try:
        return nodes.detail(conn, signal)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e

@router.get("/timeline")
def holding_timeline(
    start: Optional[str] = None,  # noqa: UP045
    end: Optional[str] = None,  # noqa: UP045
) -> list[dict[str, Any]]:
    """持仓区间: 连续持有的节点合并为一段, 用来核对买入/持有/卖出节奏。"""
    conn = get_conn()
    core_store.ensure_schema(conn)
    return nodes.timeline(conn, start, end)

@router.post("/core/rebuild")
def core_rebuild(req: RebuildRequest) -> dict[str, Any]:
    try:
        return _TASKS.start(CORE, _core_work(req), on_finished=_warm_latest_screen)
    except TaskBusy as error:
        raise HTTPException(status_code=409, detail="core8 换仓节点正在回填") from error

@router.get("/core/status")
def core_status() -> dict[str, Any]:
    return _TASKS.status(CORE)
