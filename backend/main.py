"""DailyScope 后端入口: 原始数据 + 日度复盘接口。"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from data.store import analytics_repo, event_calendar_repo
from data.store.database import get_conn
from ops import calendar_sync
from ops import scheduler as refresh_scheduler
from pages.architecture import router as architecture_api
from pages.calendar import router as calendar_api
from pages.daily import router as dailypick_api
from pages.daily.review import defense as defense_service
from pages.daily.review import store as daily_store
from pages.etf import router as etfs_api
from pages.jobs import readiness as dataset_api
from pages.jobs import router as data_api
from pages.macro import router as macro_api
from pages.strategy import router as strategy_api
from services import macro_intraday, strategy_store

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
    event_calendar_repo.ensure_schema(get_conn())
    strategy_store.ensure_schema(get_conn())
    refresh_scheduler.start()
    macro_intraday.start()
    calendar_sync.start()
    # 防御篮子全量计算一次约 10 秒；启动后后台预热，首屏 /defense 直接命中缓存。
    defense_service.warm_async()


@app.on_event("shutdown")
def _stop_refresh() -> None:
    refresh_scheduler.stop()
    macro_intraday.stop()
    calendar_sync.stop()


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


app.include_router(etfs_api.router)
app.include_router(data_api.router)
app.include_router(dataset_api.router)
app.include_router(macro_api.router)
app.include_router(dailypick_api.router)
app.include_router(strategy_api.router)
app.include_router(calendar_api.router)
app.include_router(architecture_api.router)
