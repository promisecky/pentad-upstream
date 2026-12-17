"""全量重建：手动冷启动/修复，不参与定时调度。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Optional

from app.application.runtime.watermarks import refresh_watermarks
from app.application.seed import SeedStore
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
    use_seed: bool = True


class RebuildAllData:
    def __init__(
        self,
        calendar: CalendarAPI,
        market: MarketDataAPI,
        macro: MacroAPI,
        rankings: RankingAPI,
        allweather: AllWeatherAPI,
        seed: SeedStore | None = None,
    ) -> None:
        self.calendar = calendar
        self.market = market
        self.macro = macro
        self.rankings = rankings
        self.allweather = allweather
        self.seed = seed

    def run(self, request: RebuildRequest, report: Report = None) -> dict[str, Any]:
        steps: list[dict[str, Any]] = []

        def step(name: str, fn: Callable[[], Any]) -> Any:
            if report:
                report(name)
            result = fn()
            steps.append({"name": name, "result": result})
            return result

        seed_result: dict[str, Any] | None = None
        if request.use_seed and self.seed is not None:
            def seed_progress(table: str, done: int, total: int) -> None:
                if report:
                    report(f"种子 {table} {done}/{total}")

            restored = step(
                "种子数据",
                lambda: self.seed.restore(get_conn(), on_rows=seed_progress),
            )
            if not restored.get("skipped"):
                seed_result = restored
                step("ETF 分类初始化", self.market.bootstrap_etf_categories)
                step("宏观10日均值补齐", self.macro.backfill_up_ratio_ma10)
        seed_cutoff = (
            str(seed_result.get("cutoff"))[:10]
            if seed_result is not None and seed_result.get("cutoff")
            else None
        )

        step("交易日历", lambda: self.calendar.refresh(force=True))
        end = request.end or self.calendar.last_trading_day(datetime.now().date().isoformat())
        if end is None:
            raise RuntimeError("没有可用交易日")
        if seed_cutoff and seed_cutoff > end:
            raise ValueError(f"种子截止日 {seed_cutoff} 晚于请求截止日 {end}")
        start = request.start or CORE_ANCHOR
        if start > end:
            raise ValueError(f"start={start} 晚于 end={end}")

        from_seed = seed_cutoff is not None
        seed_complete = bool(seed_cutoff and seed_cutoff >= end)
        if from_seed and not seed_complete:
            # 种子只负责历史；之后的日期继续走在线增量。
            step("ETF 清单", self.market.refresh_universe)
            if request.marketdata:
                step(
                    "ETF 增量日线",
                    lambda: self.market.backfill_daily_incremental(seed_cutoff),
                )
                step("指数增量", self.market.backfill_index)
            if request.shares:
                step("份额增量", lambda: self.market.backfill_shares_range(end))
                step("份额折算甄别", self.market.detect_share_conversions)
            step("复权审计", self.market.audit_adjustments)

            derived_start = max(start, seed_cutoff)
            if request.macro:
                step("宏观事实", lambda: self.macro.rebuild(derived_start, end))
                if request.breadth_end_only:
                    step("宏观广度（末日）", lambda: self.macro.rebuild_breadth(end))

            if request.rankings:
                days = [
                    day
                    for day in self.calendar.trading_days(derived_start, end)
                    if day > seed_cutoff
                ]
                for index, day in enumerate(days, 1):
                    if report:
                        report(f"排名 {index}/{len(days)} {day}")
                    self.rankings.build_day(day)
                steps.append({"name": "每日排名", "result": {"days": len(days)}})

            if request.allweather:
                step(
                    "全天候重建",
                    lambda: self.allweather.run(
                        start if request.reset_allweather else seed_cutoff,
                        end,
                        reset=request.reset_allweather,
                    ),
                )
        elif seed_complete:
            if request.allweather and request.reset_allweather:
                step(
                    "全天候重建",
                    lambda: self.allweather.run(start, end, reset=True),
                )
            steps.append(
                {
                    "name": "在线补齐",
                    "result": {"skipped": f"种子已覆盖到 {seed_cutoff}，无需联网补齐"},
                }
            )
        else:
            # 没有种子或种子不可用时，保持原来的全量在线路径。
            step("ETF 清单", self.market.refresh_universe)
            # 分类实体必须先于宏观事实/主题份额因子初始化。
            step("ETF 分类初始化", self.market.bootstrap_etf_categories)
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
            "seed": seed_result,
            "steps": steps,
            "watermarks": watermarks,
        }
