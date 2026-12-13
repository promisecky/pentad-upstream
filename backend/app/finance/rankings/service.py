"""排名事实服务：构建 ranking_daily / ranking_run / ranking_detail_daily。"""

from __future__ import annotations

from typing import Any

from app.core.db import get_conn
from app.finance.rankings import build
from app.finance.rankings import factors as factor_store


class RankingService:
    def build_day(self, day: str) -> dict[str, Any]:
        return build.build_day(get_conn(), day)

    def factors(self, strategy: str, day: str) -> dict[str, Any] | None:
        return factor_store.get(get_conn(), strategy, day)
