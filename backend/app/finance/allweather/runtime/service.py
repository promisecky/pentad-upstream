"""全天候服务：历史回填与单日落库。"""

from __future__ import annotations

from typing import Any

from app.core.db import get_conn
from app.finance.allweather.runtime import official, pipeline, preview


class AllWeatherService:
    def run(self, start: str, end: str | None = None, reset: bool = False) -> dict[str, Any]:
        return pipeline.run_allweather(get_conn(), start=start, end=end, reset=reset)

    def run_day_if_stale(self, day: str) -> dict[str, Any]:
        return pipeline.run_day_if_stale(get_conn(), day)

    def preview(
        self,
        day: str,
        *,
        market: dict[str, Any] | None,
        attack_payload: dict[str, Any] | None,
        defense_payload: dict[str, Any] | None,
    ) -> dict[str, Any]:
        return preview.build_today_preview(
            get_conn(),
            day,
            market=market,
            attack_payload=attack_payload,
            defense_payload=defense_payload,
        )

    def latest_official(self, day: str | None = None) -> dict[str, Any] | None:
        return official.latest_official(get_conn(), day)
