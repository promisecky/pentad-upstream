"""全天候模块对外接口。"""

from __future__ import annotations

from typing import Any, Protocol


class AllWeatherAPI(Protocol):
    """全天候日度：历史回填、单日补算与今日只读预估。"""

    def run(self, start: str, end: str | None = None, reset: bool = False) -> dict[str, Any]: ...

    def run_day_if_stale(self, day: str) -> dict[str, Any]: ...

    def preview(
        self,
        day: str,
        *,
        market: dict[str, Any] | None,
        attack_payload: dict[str, Any] | None,
        defense_payload: dict[str, Any] | None,
    ) -> dict[str, Any]: ...

    def latest_official(self, day: str | None = None) -> dict[str, Any] | None: ...


_API: AllWeatherAPI | None = None


def get_api() -> AllWeatherAPI:
    global _API
    if _API is None:
        from app.finance.allweather.runtime.service import AllWeatherService

        _API = AllWeatherService()
    return _API
