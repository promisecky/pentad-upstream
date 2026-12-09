"""Jobs 页的 /api/data 出口：后台线程执行回填, 同一任务同时只跑一个实例。

除单个任务外, 提供「一键准备」: 空库按依赖顺序跑通日度复盘所需全部数据。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from domains.marketdata.repositories import calendar as calendar_repo
from domains.scoring.core import rebalance
from domains.shared.background import ProgressFn, TaskBusy, TaskRunner, WorkFn
from domains.shared.db import get_conn
from pipelines.fetch import jobs
from pipelines.refresh import scheduler
from pipelines.startup import bootstrap

router = APIRouter(prefix="/api/data", tags=["data"])

_TASKS = TaskRunner()


class JobRequest(BaseModel):
    job: str
    start_date: Optional[str] = None  # noqa: UP045 — pydantic v2 + py3.9 无法在运行时解析 `X | None`
    end_date: Optional[str] = None  # noqa: UP045


def _work(name: str) -> WorkFn:
    def run(progress: ProgressFn) -> dict:
        return jobs.run_job(name, on_progress=progress)

    return run


_SLOT_IDS = {slot for slot, _ in scheduler.RUN_SLOTS}


def _task_state(task_id: str, status: dict[str, Any], today: str) -> tuple[str, str | None]:
    """把调度器全局状态映射到单个任务：只有当前槽位显示 running/failed/skipped。"""
    running_slot = status.get("slot")
    state = status.get("state")
    if task_id == "tick":
        # 心跳本身没有阶段；阶段属于当前正在执行的槽位，避免把 shares 的阶段挂到 tick 上。
        return ("running" if state == "running" else "idle", None)
    if task_id in _SLOT_IDS:
        if running_slot == task_id and state == "running":
            return "running", status.get("stage")
        if (status.get("done") or {}).get(task_id) == today:
            return "done", None
        if running_slot == task_id and state in ("failed", "skipped"):
            return str(state), status.get("detail")
        return "idle", None
    return "event", None


def _core_cycle_run(now: datetime, calendar: list[str]) -> tuple[str | None, str | None]:
    """每 5 个交易日节点：返回（上次节点, 下次节点 18:30）。

    节点日当天 18:30 前，把当天算作下一次执行；收盘后则指向下一个节点。
    """
    conn = get_conn()
    last_bar = conn.execute("SELECT MAX(date) FROM etf_daily").fetchone()[0]
    if not last_bar:
        return None, None
    nodes = rebalance.rebalance_nodes(calendar, end=last_bar)
    if not nodes:
        return None, None
    latest = nodes[-1]
    today = now.strftime("%Y-%m-%d")
    if latest == today and (now.hour, now.minute) < (18, 30):
        return (nodes[-2] if len(nodes) > 1 else None), f"{today} 18:30:00"
    nxt = rebalance.next_rebalance(calendar, latest)
    return latest, (f"{nxt} 18:30:00" if nxt else None)


def build_schedules(now: datetime | None = None) -> dict[str, Any]:
    """定时任务页：静态执行逻辑 + 下次执行时间 + 当前调度状态。"""
    now = now or datetime.now()
    status = scheduler.status()
    calendar = calendar_repo.all_dates()
    today = now.strftime("%Y-%m-%d")
    tasks: list[dict[str, Any]] = []
    for spec in scheduler.specs():
        task = dict(spec)
        task_id = str(task["id"])
        state, detail = _task_state(task_id, status, today)
        task["state"] = state
        task["state_detail"] = detail
        task["next_run"] = scheduler.next_run_for(task_id, now, calendar)
        task["last_done"] = (status.get("done") or {}).get(task_id)
        if task_id == "tick":
            task["last_done"] = status.get("last_tick_at")
        if task_id == "core_cycle":
            task["last_done"], task["next_run"] = _core_cycle_run(now, calendar)
        tasks.append(task)
    return {
        "server_now": now.strftime("%Y-%m-%d %H:%M:%S"),
        "tasks": tasks,
        "scheduler": status,
    }


@router.post("/jobs")
def start_job(req: JobRequest) -> dict:
    if req.job not in jobs.JOB_FNS:
        raise HTTPException(status_code=400, detail=f"未知任务 {req.job}, 可选: {sorted(jobs.JOB_FNS)}")
    if bootstrap.status()["state"] == "running":
        raise HTTPException(status_code=409, detail="一键准备正在运行, 请等待完成后再单独执行任务")
    try:
        _TASKS.start(req.job, _work(req.job))
    except TaskBusy as error:
        raise HTTPException(status_code=409, detail=f"{req.job} 正在运行") from error
    return {"job": req.job, "state": "running"}


@router.get("/jobs")
def list_jobs() -> dict[str, dict[str, Any]]:
    return _TASKS.statuses()


@router.get("/scheduler")
def scheduler_status() -> dict[str, Any]:
    """收盘自动刷新链的状态: 当前阶段、今晚完成的槽位与下次执行时间。"""
    return scheduler.status()


@router.get("/schedules")
def schedules() -> dict[str, Any]:
    """定时任务页: 全部后台任务的定义、执行逻辑、影响数据与倒计时。"""
    return build_schedules()


@router.post("/bootstrap")
def start_bootstrap() -> dict[str, Any]:
    """一键准备: 空库也能从零拉齐日度复盘所需数据(幂等, 重复执行只补缺口)。"""
    busy = _TASKS.running_keys()
    if busy:
        raise HTTPException(status_code=409, detail=f"任务 {busy[0]} 正在运行, 请等待完成后再一键准备")
    return bootstrap.start()


@router.get("/bootstrap")
def bootstrap_status() -> dict[str, Any]:
    """一键准备进度: 各阶段状态/进度与整体百分比。"""
    return bootstrap.status()
