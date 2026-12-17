"""L1 原始行情服务：清单、K线、份额、指数、复权、实时行情。"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from app.core.db import get_conn
from app.finance.calendar.api import get_api as get_calendar_api
from app.finance.marketdata import jobs
from app.finance.marketdata.repositories import adjustments as adjust_repo
from app.finance.marketdata.repositories import daily as daily_repo
from app.finance.marketdata.repositories import etfs as etf_repo
from app.finance.marketdata.sources import realtime


class MarketDataService:
    """只读写 facts 拥有的 L1 表；不依赖其他业务模块。"""

    def active_codes(self) -> list[str]:
        return etf_repo.active_codes()

    def all_codes(self) -> list[str]:
        return etf_repo.all_codes()

    def refresh_universe(self) -> dict[str, Any]:
        return jobs.refresh_etf_list()

    def missing_codes(self, day: str) -> list[str]:
        return etf_repo.active_missing_bar(day)

    def ensure_daily(
        self, day: str, codes: Sequence[str] | None = None
    ) -> dict[str, Any]:
        selected = list(codes) if codes is not None else self.missing_codes(day)
        if not selected:
            return {"etfs": 0, "rows": 0, "blocked": False}
        return jobs.backfill_daily(codes=selected)

    def backfill_daily_full(self) -> dict[str, Any]:
        return jobs.backfill_daily(full=True)

    def backfill_daily_incremental(self, cutoff: str) -> dict[str, Any]:
        """种子恢复后的增量：不重拉已有历史，跳过从未有过 K 线的旧标的。

        种子已覆盖最近交易日时直接跳过，避免部署当天仍对全市场发请求。
        """
        latest_trading = get_calendar_api().last_trading_day(
            datetime.now().date().isoformat()
        )
        if not latest_trading or latest_trading <= cutoff:
            return {"etfs": 0, "rows": 0, "blocked": False, "message": "种子已覆盖最新交易日"}
        stats = daily_repo.stats_per_code()
        selected: list[str] = []
        for row in get_conn().execute(
            "SELECT code, list_date FROM etfs WHERE status='active' ORDER BY code"
        ):
            code = str(row["code"])
            list_date = str(row["list_date"])[:10] if row["list_date"] else None
            if code in stats or (list_date is not None and list_date > cutoff):
                selected.append(code)
        return jobs.backfill_daily(codes=selected)

    def ensure_index(self, day: str) -> dict[str, Any]:
        return jobs.backfill_index()

    def backfill_index(self) -> dict[str, Any]:
        return jobs.backfill_index()

    def backfill_shares_range(self, end: str, recent_days: int = 0) -> dict[str, Any]:
        return jobs.backfill_shares(recent_days=recent_days, end_date=end)

    def detect_share_conversions(self) -> dict[str, Any]:
        return jobs.detect_share_conversions()

    def final_bar_ready(self, now: Any = None) -> bool:
        return jobs.final_bar_ready(now)

    def daily_latest(self) -> str | None:
        row = get_conn().execute("SELECT MAX(date) FROM etf_daily").fetchone()
        return str(row[0])[:10] if row and row[0] else None

    def ensure_shares(self, day: str, recent_days: int = 4) -> dict[str, Any]:
        return jobs.backfill_shares(recent_days=recent_days, end_date=day)

    def audit_adjustments(self) -> dict[str, Any]:
        return jobs.audit_adjustments()

    def quotes(
        self, codes: Sequence[str], timeout: float | None = None
    ) -> dict[str, dict[str, Any]]:
        if timeout is None:
            return realtime.fetch_quotes(list(codes))
        return realtime.fetch_quotes(list(codes), timeout=timeout)

    def is_trading_time(self, now: Any = None) -> bool:
        return realtime.is_trading_time() if now is None else realtime.is_trading_time(now)

    def qfq_revision(self) -> str:
        return adjust_repo.qfq_revision(get_conn()) or ""

    def bootstrap_etf_categories(self) -> dict[str, Any]:
        from app.finance.marketdata.repositories import categories as category_repo

        return category_repo.bootstrap_if_needed(get_conn())

    def save_etf_categories(self, items: list[dict[str, Any]]) -> dict[str, Any]:
        from app.finance.marketdata.repositories import categories as category_repo

        return category_repo.save_categories(items)

    def save_etf_category_rule(self, payload: dict[str, Any]) -> dict[str, Any]:
        from app.finance.marketdata.repositories import categories as category_repo

        return category_repo.save_rule(payload)

    def delete_etf_category_rule(self, rule_id: int) -> dict[str, Any]:
        from app.finance.marketdata.repositories import categories as category_repo

        return category_repo.delete_rule(rule_id)
