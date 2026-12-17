"""组合根：构造模块服务并注册模块 schema。

这是唯一允许同时 import 多个业务模块的顶层文件；模块之间不得互相 import 实现，
只能依赖对方 api.py 的 Protocol。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.application.calendar import RefreshCalendar
from app.application.etf_categories import ManageEtfCategories
from app.application.etf_list import RefreshEtfList
from app.application.rebuild import RebuildAllData
from app.application.seed import SeedStore
from app.application.settlement import SettleTradingDay
from app.application.shares import BackfillShares
from app.application.snapshot import CaptureIntradaySnapshot
from app.application.status import StatusService
from app.application.tasks import TaskRunner
from app.core import pipeline_schema
from app.core import schema as core_schema
from app.core.db import get_conn
from app.finance import schema as finance_schema
from app.finance.allweather import schema as allweather_schema
from app.finance.allweather.api import AllWeatherAPI
from app.finance.allweather.api import get_api as get_allweather_api
from app.finance.api import (
    MacroAPI,
    MarketDataAPI,
    RankingAPI,
    get_macro_api,
    get_market_api,
    get_ranking_api,
)
from app.finance.calendar import schema as calendar_schema
from app.finance.calendar.api import CalendarAPI
from app.finance.calendar.api import get_api as get_calendar_api
from app.finance.today import schema as today_schema


@dataclass(frozen=True)
class Services:
    """进程内模块服务集合；后续 Phase 逐个加入 allweather/today/trades。"""

    calendar: CalendarAPI
    market: MarketDataAPI
    macro: MacroAPI
    rankings: RankingAPI
    allweather: AllWeatherAPI


def build_services() -> Services:
    return Services(
        calendar=get_calendar_api(),
        market=get_market_api(),
        macro=get_macro_api(),
        rankings=get_ranking_api(),
        allweather=get_allweather_api(),
    )


@dataclass(frozen=True)
class Application:
    """应用层用例集合；调度器、Ops API 都从这里取动作。"""

    calendar: RefreshCalendar
    etf_list: RefreshEtfList
    etf_categories: ManageEtfCategories
    shares: BackfillShares
    rebuild: RebuildAllData
    settlement: SettleTradingDay
    snapshot: CaptureIntradaySnapshot
    status: StatusService
    tasks: TaskRunner


_APPLICATION: Application | None = None


def build_application() -> Application:
    global _APPLICATION
    services = build_services()
    tasks = TaskRunner()
    application = Application(
        calendar=RefreshCalendar(services.calendar),
        etf_list=RefreshEtfList(services.market),
        etf_categories=ManageEtfCategories(services.market),
        shares=BackfillShares(services.calendar, services.market),
        rebuild=RebuildAllData(
            services.calendar,
            services.market,
            services.macro,
            services.rankings,
            services.allweather,
            seed=SeedStore(),
        ),
        settlement=SettleTradingDay(
            services.calendar,
            services.market,
            services.macro,
            services.rankings,
            services.allweather,
        ),
        snapshot=CaptureIntradaySnapshot(
            services.calendar,
            services.market,
            services.allweather,
        ),
        status=StatusService(tasks),
        tasks=tasks,
    )
    _APPLICATION = application
    return application


def get_application() -> Application:
    if _APPLICATION is None:
        return build_application()
    return _APPLICATION


def ensure_schemas(conn: Any = None) -> None:
    """按依赖顺序建表：core → calendar → facts → allweather → today → ops。"""

    conn = conn or get_conn()
    core_schema.ensure_schema(conn)
    calendar_schema.ensure_schema(conn)
    finance_schema.ensure_schema(conn)
    allweather_schema.ensure_schema(conn)
    today_schema.ensure_schema(conn)
    pipeline_schema.ensure_schema(conn)
