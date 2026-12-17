"""全天候 section：最新正式记录与今日策略视图（preview/official 模式）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.application.queries.today.common import _now, _today
from app.application.queries.today.status import status
from app.core.db import get_conn
from app.finance.allweather.api import get_api as get_allweather_api
from app.finance.calendar.api import get_api as get_calendar_api
from app.finance.today.data import repo as today_repo


def official(now: datetime | None = None) -> dict[str, Any]:
    """最新已落库全天候正式记录 section；供当前持仓与正式策略回退共用。"""
    today = _today(_now(now))
    official_data = get_allweather_api().latest_official(today)
    return {
        "source": "official",
        "as_of": (official_data or {}).get("created_at") or (official_data or {}).get("date"),
        "data": official_data,
    }


def strategy(now: datetime | None = None) -> dict[str, Any]:
    """今日策略视图元信息；preview 模式携带实时预估 payload，official 模式由 official section 提供数据。"""
    moment = _now(now)
    today = _today(moment)
    status_data = status(now=moment)

    if status_data["mode"] == "settled":
        official_data = get_allweather_api().latest_official(today)
        return {
            "mode": "official",
            "source": "official",
            "as_of": (official_data or {}).get("created_at"),
            "preview": None,
        }

    calendar = get_calendar_api()
    if calendar.is_trading_day(today) and status_data["session"] != "pre_open":
        conn = get_conn()
        snapshot = today_repo.latest(conn, today_repo.PREVIEW_KIND, today)
        if snapshot is not None:
            payload = snapshot["payload"]
            return {
                "mode": "preview",
                "source": "preview",
                "as_of": payload.get("generated_at") or snapshot["snapshot_at"],
                "preview": payload,
            }
        # 未到定时快照窗口或尚无物化快照时，不在此处计算 preview；回退最近正式记录。

    official_data = get_allweather_api().latest_official(today)
    return {
        "mode": "official",
        "source": "official",
        "as_of": (official_data or {}).get("created_at"),
        "preview": None,
    }
