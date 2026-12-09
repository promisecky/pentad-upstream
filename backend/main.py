"""DailyScope 后端入口: 原始数据 + 日度复盘接口。"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from domains.facts import store as analytics_repo
from domains.macro import intraday as macro_intraday
from domains.shared.db import get_conn
from domains.strategy import defense as defense_service
from domains.strategy import store as strategy_store
from legacy.daily_review import store as daily_store
from pages.architecture import router as architecture_api
from pages.etfs import router as etfs_api
from pages.jobs import readiness as dataset_api
from pages.jobs import router as data_api
from pages.jobs.dailypick_admin import router as legacy_dailypick_api
from pages.macro import router as macro_api
from pages.strategy import router as strategy_api
from pages.strategy.today.dailypick import router as dailypick_api
from pipelines.refresh import scheduler as refresh_scheduler

app = FastAPI(title="Pentad", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _init_db() -> None:
    daily_store.ensure_schema(get_conn())
    analytics_repo.ensure_schema(get_conn())
    strategy_store.ensure_schema(get_conn())
    refresh_scheduler.start()
    macro_intraday.start()
    # 防御篮子全量计算一次约 10 秒；启动后后台预热，首屏 /defense 直接命中缓存。
    defense_service.warm_async()


@app.on_event("shutdown")
def _stop_refresh() -> None:
    refresh_scheduler.stop()
    macro_intraday.stop()


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


app.include_router(etfs_api.router)
app.include_router(data_api.router)
app.include_router(dataset_api.router)
app.include_router(macro_api.router)
app.include_router(dailypick_api)
app.include_router(legacy_dailypick_api)
app.include_router(strategy_api.router)
app.include_router(architecture_api.router)
