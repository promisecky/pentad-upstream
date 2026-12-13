"""全量重建：手动冷启动/修复，不参与定时调度。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Optional

from app.application.watermarks import refresh_watermarks
from app.core.db import get_conn
from app.finance.allweather.api import AllWeatherAPI
from app.finance.api import MacroAPI, MarketDataAPI, RankingAPI
from app.finance.calendar.api import CalendarAPI
from app.finance.rankings.constants import CORE_ANCHOR

Report = Optional[Callable[[str], None]]


@dataclass(frozen=True)
class RebuildRequest:
    start: str | None = None
    end: str | None = None
    marketdata: bool = True
    shares: bool = True
    macro: bool = True
    rankings: bool = True
    allweather: bool = True
    reset_allweather: bool = False
    breadth_end_only: bool = True


class RebuildAllData:
    def __init__(
        self,
        calendar: CalendarAPI,
        market: MarketDataAPI,
        macro: MacroAPI,
        rankings: RankingAPI,
        allweather: AllWeatherAPI,
    ) -> None:
        self.calendar = calendar
        self.market = market
        self.macro = macro
        self.rankings = rankings
        self.allweather = allweather

    def run(self, request: RebuildRequest, report: Report = None) -> dict[str, Any]:
        steps: list[dict[str, Any]] = []

        def step(name: str, fn: Callable[[], Any]) -> Any:
            if report:
                report(name)
            result = fn()
            steps.append({"name": name, "result": result})
            return result

        step("交易日历", lambda: self.calendar.refresh(force=True))
        end = request.end or self.calendar.last_trading_day(datetime.now().date().isoformat())
        if end is None:
            raise RuntimeError("没有可用交易日")
        start = request.start or CORE_ANCHOR
        if start > end:
            raise ValueError(f"start={start} 晚于 end={end}")

        step("ETF 清单", self.market.refresh_universe)
        if request.marketdata:
            step("ETF 全历史日线", self.market.backfill_daily_full)
            step("指数全历史", self.market.backfill_index)
        if request.shares:
            step("份额全历史", lambda: self.market.backfill_shares_range(end))
            step("份额折算甄别", self.market.detect_share_conversions)
        step("复权审计", self.market.audit_adjustments)

        if request.macro:
            step("宏观事实", lambda: self.macro.rebuild(start, end))
            if request.breadth_end_only:
                step("宏观广度（末日）", lambda: self.macro.rebuild_breadth(end))

        if request.rankings:
            days = self.calendar.trading_days(start, end)
            for index, day in enumerate(days, 1):
                if report:
                    report(f"排名 {index}/{len(days)} {day}")
                self.rankings.build_day(day)
            steps.append({"name": "每日排名", "result": {"days": len(days)}})

        if request.allweather:
            step(
                "全天候重建",
                lambda: self.allweather.run(start, end, reset=request.reset_allweather),
            )

        watermarks = refresh_watermarks(get_conn())
        return {
            "start": start,
            "end": end,
            "steps": steps,
            "watermarks": watermarks,
        }
