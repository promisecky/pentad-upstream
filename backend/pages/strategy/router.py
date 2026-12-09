"""策略 API 聚合入口：只 include 子页面路由，不写业务逻辑。"""

from __future__ import annotations

from fastapi import APIRouter

from pages.strategy.backtest.router import router as backtest_router
from pages.strategy.today.router import router as today_router
from pages.strategy.trades.router import router as trades_router

router = APIRouter()
router.include_router(today_router)
router.include_router(trades_router)
router.include_router(backtest_router)
