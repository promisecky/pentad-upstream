"""事实数据模块的对外接口。

MarketDataAPI 负责 L1 原始行情（ETF 清单/K线/份额/指数/复权/实时行情）；
macro/rankings 子接口在后续 Phase 加入。其他模块不得直接 import marketdata 内部实现。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol


class MarketDataAPI(Protocol):
    """L1 原始行情接口。"""

    def active_codes(self) -> list[str]: ...

    def all_codes(self) -> list[str]: ...

    def refresh_universe(self) -> dict[str, Any]: ...

    def missing_codes(self, day: str) -> list[str]: ...

    def ensure_daily(
        self, day: str, codes: Sequence[str] | None = None
    ) -> dict[str, Any]: ...

    def backfill_daily_full(self) -> dict[str, Any]: ...

    def backfill_daily_incremental(self, cutoff: str) -> dict[str, Any]: ...

    def ensure_index(self, day: str) -> dict[str, Any]: ...

    def backfill_index(self) -> dict[str, Any]: ...

    def ensure_shares(self, day: str, recent_days: int = 4) -> dict[str, Any]: ...

    def backfill_shares_range(self, end: str, recent_days: int = 0) -> dict[str, Any]: ...

    def detect_share_conversions(self) -> dict[str, Any]: ...

    def final_bar_ready(self, now: Any = None) -> bool: ...

    def daily_latest(self) -> str | None: ...

    def audit_adjustments(self) -> dict[str, Any]: ...

    def quotes(
        self, codes: Sequence[str], timeout: float | None = None
    ) -> dict[str, dict[str, Any]]: ...

    def is_trading_time(self, now: Any = None) -> bool: ...

    def qfq_revision(self) -> str: ...

    def bootstrap_etf_categories(self) -> dict[str, Any]: ...

    def save_etf_categories(self, items: list[dict[str, Any]]) -> dict[str, Any]: ...

    def save_etf_category_rule(self, payload: dict[str, Any]) -> dict[str, Any]: ...

    def delete_etf_category_rule(self, rule_id: int) -> dict[str, Any]: ...


_API: MarketDataAPI | None = None


def get_market_api() -> MarketDataAPI:
    global _API
    if _API is None:
        from app.finance.marketdata.service import MarketDataService

        _API = MarketDataService()
    return _API


class MacroAPI(Protocol):
    """L2 宏观事实接口。"""

    def rebuild(self, start: str, end: str | None = None) -> dict[str, Any]: ...

    def rebuild_breadth(self, day: str) -> dict[str, Any]: ...

    def backfill_up_ratio_ma10(self) -> dict[str, Any]: ...

    def history(self) -> list[dict[str, Any]]: ...

    def regime(self, below_ma250: Any, breadth: Any, threshold: Any) -> str | None: ...


_MACRO_API: MacroAPI | None = None


def get_macro_api() -> MacroAPI:
    global _MACRO_API
    if _MACRO_API is None:
        from app.finance.macro.service import MacroService

        _MACRO_API = MacroService()
    return _MACRO_API


class RankingAPI(Protocol):
    """L4 每日排名接口。"""

    def build_day(self, day: str) -> dict[str, Any]: ...

    def factors(self, strategy: str, day: str) -> dict[str, Any] | None: ...


_RANKING_API: RankingAPI | None = None


def get_ranking_api() -> RankingAPI:
    global _RANKING_API
    if _RANKING_API is None:
        from app.finance.rankings.service import RankingService

        _RANKING_API = RankingService()
    return _RANKING_API


