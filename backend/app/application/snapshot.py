"""盘中 snapshot：批量行情 -> 宏观估算 -> 排名快照（60s）-> 策略 preview。

只写 snapshot 表；不写任何 official 事实表。
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any, Callable, Optional

from app.core.config import SNAPSHOT_RANKING_INTERVAL_SEC
from app.core.db import get_conn
from app.finance.allweather.api import AllWeatherAPI, PreviewRequest
from app.finance.api import MarketDataAPI
from app.finance.calendar.api import CalendarAPI
from app.finance.rankings.build import build_intraday_rankings
from app.finance.today.data import repo as today_repo
from app.finance.today.data.store import save_snapshot
from app.finance.today.sampling import intraday

Report = Optional[Callable[[str], None]]

INDEX_CODE = "000300"


def _in_window(now: datetime) -> bool:
    hm = (now.hour, now.minute)
    return (9, 15) <= hm < (15, 5) and not ((11, 30) <= hm < (13, 0))


class CaptureIntradaySnapshot:
    def __init__(
        self,
        calendar: CalendarAPI,
        market: MarketDataAPI,
        allweather: AllWeatherAPI,
        ranking_interval_sec: int = SNAPSHOT_RANKING_INTERVAL_SEC,
    ) -> None:
        self.calendar = calendar
        self.market = market
        self.allweather = allweather
        self.ranking_interval_sec = ranking_interval_sec
        self._last_ranking_at = 0.0
        self._last_attack: dict[str, Any] | None = None
        self._last_defense: dict[str, Any] | None = None

    def run(
        self,
        now: datetime | None = None,
        force: bool = False,
        report: Report = None,
    ) -> dict[str, Any]:
        moment = now or datetime.now()
        day = moment.date().isoformat()
        if not self.calendar.is_trading_day(day):
            return {"skipped": True, "reason": "非交易日"}
        if not force and not _in_window(moment):
            return {"skipped": True, "reason": "不在采样窗口"}

        codes = list(dict.fromkeys([*self.market.active_codes(), INDEX_CODE]))
        if report:
            report(f"抓取实时行情 {len(codes)} 只")
        quotes = self.market.quotes(codes, timeout=8.0)
        if not quotes:
            return {"skipped": True, "reason": "实时行情为空"}

        conn = get_conn()
        macro = intraday.compute(conn, now=moment, force=True, quotes=quotes)
        if report:
            report(f"宏观 breadth60={macro.get('breadth60')}")

        snapshot_at = moment.strftime("%Y-%m-%d %H:%M:%S")
        live_quotes = {
            code: quote
            for code, quote in quotes.items()
            if str((quote or {}).get("time") or "").startswith(day)
        }
        ranking_updated = False
        should_rank = (force or time.monotonic() - self._last_ranking_at >= self.ranking_interval_sec) and bool(
            live_quotes
        )
        if should_rank:
            attack, defense = build_intraday_rankings(conn, day, live_quotes)
            save_snapshot(conn, "ranking_attack", day, snapshot_at, attack)
            save_snapshot(conn, "ranking_defense", day, snapshot_at, defense)
            self._last_attack, self._last_defense = attack, defense
            self._last_ranking_at = time.monotonic()
            ranking_updated = True
            if report:
                report(f"盘中排名 attack={len(attack['rows'])} defense={len(defense['rows'])}")
        else:
            attack = self._last_attack
            defense = self._last_defense
            if attack is None or defense is None:
                attack_snapshot = today_repo.latest(conn, "ranking_attack", day)
                defense_snapshot = today_repo.latest(conn, "ranking_defense", day)
                attack = attack_snapshot["payload"] if attack_snapshot else None
                defense = defense_snapshot["payload"] if defense_snapshot else None

        preview = self.allweather.preview(
            PreviewRequest.from_payloads(
                day,
                market=macro,
                attack_payload=attack,
                defense_payload=defense,
            )
        )
        save_snapshot(conn, today_repo.PREVIEW_KIND, day, snapshot_at, preview.to_dict())
        if report:
            report(f"策略 preview={preview.status}")
        return {
            "trade_date": day,
            "as_of": snapshot_at,
            "macro": macro,
            "ranking_updated": ranking_updated,
            "strategy_status": preview.status,
        }
