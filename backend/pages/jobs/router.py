"""Jobs 页的 /api/data 出口：后台线程执行回填, 同一任务同时只跑一个实例。

除单个任务外, 提供「一键准备」: 空库按依赖顺序跑通日度复盘所需全部数据。
"""

from __future__ import annotations

import threading
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ops import bootstrap, jobs, scheduler

router = APIRouter(prefix="/api/data", tags=["data"])

_LOCK = threading.Lock()
_STATUS: dict[str, dict[str, Any]] = {}


class JobRequest(BaseModel):
    job: str
    start_date: Optional[str] = None  # noqa: UP045 — pydantic v2 + py3.9 无法在运行时解析 `X | None`
    end_date: Optional[str] = None  # noqa: UP045


def _progress(job: str) -> Any:
    def report(done: int, total: int, msg: str) -> None:
        with _LOCK:
            _STATUS[job] = {"state": "running", "done": done, "total": total, "msg": msg}

    return report


def _execute(req: JobRequest) -> dict:
    """按任务名显式分发(各任务签名不同, 不用统一 kwargs 硬塞)。"""
    progress = _progress(req.job)
    if req.job == "backfill_daily":
        return jobs.backfill_daily(on_progress=progress)
    if req.job == "backfill_shares":
        return jobs.backfill_shares(on_progress=progress)
    if req.job == "backfill_index":
        return jobs.backfill_index(on_progress=progress)
    if req.job == "refresh_etf_list":
        return jobs.refresh_etf_list()
    if req.job == "detect_share_conversions":
        return jobs.detect_share_conversions(on_progress=progress)
    return jobs.refresh_calendar()


@router.post("/jobs")
def start_job(req: JobRequest) -> dict:
    if req.job not in jobs.JOB_FNS:
        raise HTTPException(status_code=400, detail=f"未知任务 {req.job}, 可选: {sorted(jobs.JOB_FNS)}")
    if bootstrap.status()["state"] == "running":
        raise HTTPException(status_code=409, detail="一键准备正在运行, 请等待完成后再单独执行任务")
    with _LOCK:
        if _STATUS.get(req.job, {}).get("state") == "running":
            raise HTTPException(status_code=409, detail=f"{req.job} 正在运行")
        _STATUS[req.job] = {"state": "running", "done": 0, "total": 0, "msg": "启动中"}

    def run() -> None:
        try:
            result = _execute(req)
            with _LOCK:
                _STATUS[req.job] = {"state": "done", "result": result}
        except Exception as e:  # noqa: BLE001 - 任务失败要落状态而不是炸掉线程
            with _LOCK:
                _STATUS[req.job] = {"state": "failed", "error": str(e)}

    threading.Thread(target=run, daemon=True).start()
    return {"job": req.job, "state": "running"}


@router.get("/jobs")
def list_jobs() -> dict[str, dict[str, Any]]:
    with _LOCK:
        return dict(_STATUS)


@router.get("/scheduler")
def scheduler_status() -> dict[str, Any]:
    """收盘自动刷新链的状态: 当前阶段、今晚完成的槽位与下次执行时间。"""
    return scheduler.status()


@router.post("/bootstrap")
def start_bootstrap() -> dict[str, Any]:
    """一键准备: 空库也能从零拉齐日度复盘所需数据(幂等, 重复执行只补缺口)。"""
    with _LOCK:
        busy = [job for job, st in _STATUS.items() if st.get("state") == "running"]
    if busy:
        raise HTTPException(status_code=409, detail=f"任务 {busy[0]} 正在运行, 请等待完成后再一键准备")
    return bootstrap.start()


@router.get("/bootstrap")
def bootstrap_status() -> dict[str, Any]:
    """一键准备进度: 各阶段状态/进度与整体百分比。"""
    return bootstrap.status()
