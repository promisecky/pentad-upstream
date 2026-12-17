"""今日页读模型：把 snapshot / official 拆成独立 section。

每个 section 都带 `source` 与 `as_of`，前端据此展示时间语义：
- macro/rankings 优先盘中 snapshot，缺失时回退最近正式事实
- strategy 在交易时段优先读盘中物化 preview，缺失时才做 15 秒 TTL 兜底计算；已结算时返回 official
- holdings 永远来自最近一次正式记录（盘中不变）
"""

from __future__ import annotations

import threading
import time
from datetime import datetime
from typing import Any, Callable

from app.core.db import get_conn
from app.finance.allweather.api import PreviewRequest
from app.finance.allweather.api import get_api as get_allweather_api
from app.finance.allweather.engine.calendar import (
    is_rebalance_node,
    next_rebalance_node,
    trading_days_between,
)
from app.finance.calendar.api import get_api as get_calendar_api
from app.finance.rankings import build as ranking_build
from app.finance.today.data import repo as today_repo
from app.finance.today.sampling import intraday
from app.finance.today.view import settled

# 物化快照缺失时的兜底：同一交易日 15 秒内只算一次，避免读请求重复计算。
_PREVIEW_FALLBACK_TTL_SEC = 15.0
_preview_fallback_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_preview_fallback_lock = threading.Lock()


def _cached_fallback_preview(day: str, load: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    with _preview_fallback_lock:
        cached = _preview_fallback_cache.get(day)
        if cached is not None and time.monotonic() - cached[0] < _PREVIEW_FALLBACK_TTL_SEC:
            return cached[1]
        preview = load()
        _preview_fallback_cache.clear()
        _preview_fallback_cache[day] = (time.monotonic(), preview)
        return preview


def _now(now: datetime | None = None) -> datetime:
    return now or datetime.now()


def _today(moment: datetime) -> str:
    return moment.date().isoformat()


def _rebalance_fields(today: str) -> dict[str, Any]:
    """今日是否为固定调仓节点 + 下一个节点；非交易日只给日期，不给剩余交易日。"""
    calendar = get_calendar_api()
    dates = tuple(calendar.all_dates())
    is_trading = calendar.is_trading_day(today)
    is_rebalance_day = bool(
        is_trading and today in dates and is_rebalance_node(dates, today)
    )
    base = today if is_trading else calendar.last_trading_day(today)
    next_date = next_rebalance_node(dates, base) if base else None
    remaining = (
        trading_days_between(dates, base, next_date)
        if base and next_date and base == today
        else None
    )
    return {
        "is_rebalance_day": is_rebalance_day,
        "next_rebalance_date": next_date,
        "trading_days_to_rebalance": remaining,
    }


def _held_weights(today: str) -> dict[str, float]:
    """最近正式记录的持仓权重：与 /api/today/holdings 同源。"""
    official = get_allweather_api().latest_official(today)
    positions = (official or {}).get("positions") or []
    return {
        str(item["code"]): float(item.get("weight") or 0.0)
        for item in positions
        if item.get("code") is not None
    }


def _annotate_snapshot(
    snapshot: dict[str, Any] | None,
    strategy: str,
    held_weights: dict[str, float],
) -> dict[str, Any] | None:
    """读时给排名行补持仓/入选标记；不改写已落库快照。"""
    if snapshot is None:
        return None
    payload = snapshot.get("payload")
    if not isinstance(payload, dict):
        return snapshot
    rows = payload.get("rows")
    if not isinstance(rows, list):
        return snapshot
    annotated_payload = {
        **payload,
        "rows": ranking_build.annotate_rows(strategy, rows, held_weights),
    }
    return {**snapshot, "payload": annotated_payload}


def _session(moment: datetime, trading_day: bool) -> str:
    if not trading_day:
        return "non_trading"
    hm = (moment.hour, moment.minute)
    if hm < (9, 15):
        return "pre_open"
    if (9, 15) <= hm < (11, 30):
        return "open"
    if (11, 30) <= hm < (13, 0):
        return "lunch"
    if (13, 0) <= hm < (15, 0):
        return "open"
    return "closed"


def _latest_fact_day(conn: Any) -> str | None:
    return settled.latest_ranking_day(conn) or settled.latest_macro_day(conn)


def status(now: datetime | None = None) -> dict[str, Any]:
    moment = _now(now)
    today = _today(moment)
    calendar = get_calendar_api()
    trading_day = calendar.is_trading_day(today)
    conn = get_conn()
    snapshot = intraday.snapshot(conn, now=moment, read_only=True)
    snapshot_today = str(snapshot.get("trade_date") or "")[:10] == today
    snapshot_ready = snapshot_today and (
        bool(snapshot.get("points")) or snapshot.get("breadth60") is not None
    )
    official = get_allweather_api().latest_official(today)
    official_date = (official or {}).get("date")
    data_date = _latest_fact_day(conn) or official_date
    session = _session(moment, trading_day)
    settlement_pending = bool(
        trading_day and session == "closed" and (official_date is None or official_date < today)
    )
    if official_date == today:
        mode = "settled"
    elif trading_day and session in {"open", "lunch"} and snapshot_ready:
        mode = "intraday"
    elif settlement_pending:
        mode = "pending_settlement"
    else:
        mode = "carried"

    return {
        "server_now": moment.strftime("%Y-%m-%d %H:%M:%S"),
        "today": today,
        "is_trading_day": trading_day,
        "session": session,
        "mode": mode,
        "official_date": official_date,
        "data_date": data_date,
        "snapshot_date": today if snapshot_ready else None,
        "snapshot_at": (snapshot.get("quote_as_of") or snapshot.get("as_of")) if snapshot_ready else None,
        "settlement_pending": settlement_pending,
        "sampling_active": bool(snapshot.get("sampling_active")),
        "is_trading": bool(snapshot.get("is_trading")),
        "next_sample_at_ms": snapshot.get("next_sample_at_ms"),
        "sample_interval_sec": snapshot.get("sample_interval_sec"),
        "ranking_interval_sec": today_repo.RANKING_INTERVAL_SEC,
        "retention_days": today_repo.RETENTION_DAYS,
    }


def macro(now: datetime | None = None) -> dict[str, Any]:
    moment = _now(now)
    today = _today(moment)
    conn = get_conn()
    settled_day = settled.latest_macro_day(conn)
    # 当日正式事实一旦落库，就优先于盘中快照；盘中只使用尚未结算的采样。
    if settled_day == today:
        data = settled.market(conn, today)
        return {
            "source": "settled",
            "as_of": data.get("as_of"),
            "data": data,
        }
    snapshot = intraday.snapshot(conn, now=moment, read_only=True)
    if str(snapshot.get("trade_date") or "")[:10] == today and (
        bool(snapshot.get("points")) or snapshot.get("breadth60") is not None
    ):
        return {
            "source": "intraday",
            "as_of": snapshot.get("quote_as_of") or snapshot.get("as_of"),
            "data": snapshot,
        }
    data = settled.market(conn, settled_day) if settled_day else settled.empty_market(today)
    return {
        "source": "carried" if settled_day else "missing",
        "as_of": data.get("as_of"),
        "data": data,
    }


def rankings(now: datetime | None = None) -> dict[str, Any]:
    moment = _now(now)
    today = _today(moment)
    conn = get_conn()
    settled_day = settled.latest_ranking_day(conn)
    settled_data = settled.rankings(conn, settled_day) if settled_day else {"attack": None, "defense": None}
    if settled_day == today:
        # 当日正式排名落库后，不再回退到同一天的盘中快照。
        attack_today = None
        defense_today = None
        attack = settled_data.get("attack")
        defense = settled_data.get("defense")
        source = "settled" if (attack or defense) else "missing"
    else:
        attack_today = today_repo.latest(conn, "ranking_attack", today)
        defense_today = today_repo.latest(conn, "ranking_defense", today)
        attack = attack_today or settled_data.get("attack")
        defense = defense_today or settled_data.get("defense")
        intraday_count = int(attack_today is not None) + int(defense_today is not None)
        if intraday_count == 2:
            source = "intraday"
        elif intraday_count == 1:
            source = "mixed"
        elif settled_day:
            source = "settled"
        else:
            source = "missing"
    timestamps = [
        item["snapshot_at"]
        for item in (attack_today, defense_today)
        if item is not None
    ] or [
        item["snapshot_at"]
        for item in (attack, defense)
        if item is not None
    ]
    held_weights = _held_weights(today)
    attack = _annotate_snapshot(attack, "attack", held_weights)
    defense = _annotate_snapshot(defense, "defense", held_weights)
    return {
        "source": source,
        "as_of": max(timestamps) if timestamps else None,
        "official_date": settled_day,
        "attack": attack,
        "defense": defense,
        **_rebalance_fields(today),
    }


def holdings(now: datetime | None = None) -> dict[str, Any]:
    today = _today(_now(now))
    official = get_allweather_api().latest_official(today)
    return {
        "source": "official",
        "as_of": (official or {}).get("created_at") or (official or {}).get("date"),
        "data": official,
        **_rebalance_fields(today),
    }


def official(now: datetime | None = None) -> dict[str, Any]:
    today = _today(_now(now))
    official_data = get_allweather_api().latest_official(today)
    return {
        "source": "official",
        "as_of": (official_data or {}).get("created_at") or (official_data or {}).get("date"),
        "data": official_data,
        **_rebalance_fields(today),
    }


def _number(value: Any) -> float | None:
    return float(value) if value is not None else None


def segment(now: datetime | None = None) -> dict[str, Any]:
    """最近调仓日 → 最近交易日的只读区间统计。

    起点固定为 T 之前最近一次调仓日；T 本身是调仓日时，T 作为上一段终点，
    新段从 T 收盘开始（0 个交易日），不在这里显示为 0% 收益。
    """
    today = _today(_now(now))
    conn = get_conn()
    state = conn.execute(
        "SELECT * FROM allweather_state_daily WHERE date <= ? ORDER BY date DESC LIMIT 1",
        (today,),
    ).fetchone()
    if state is None:
        return {
            "mode": "missing",
            "start_date": None,
            "end_date": None,
            "trading_days": 0,
            "is_rebalance_day": False,
            "portfolio_return": None,
            "portfolio_nav_start": None,
            "portfolio_nav_end": None,
            "by_code": {},
            "warnings": ["没有已结算的全天候状态"],
        }

    end = str(state["date"])[:10]
    is_rebalance = bool(state["is_rebalance"])
    start_row = conn.execute(
        "SELECT MAX(date) FROM allweather_state_daily WHERE is_rebalance=1 AND date < ?",
        (end,),
    ).fetchone()
    start = str(start_row[0])[:10] if start_row and start_row[0] else None
    start_state = (
        conn.execute("SELECT nav FROM allweather_state_daily WHERE date=?", (start,)).fetchone()
        if start
        else None
    )
    portfolio_return = (
        state["closed_segment_return"] if is_rebalance else state["segment_return"]
    )
    trading_days = 0
    by_code: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []

    if start:
        trading_days = int(
            conn.execute(
                "SELECT COUNT(*) FROM trade_calendar WHERE date > ? AND date <= ?",
                (start, end),
            ).fetchone()[0]
            or 0
        )
        rows = conn.execute(
            "SELECT s.code, s.close AS close_start, e.close AS close_end "
            "FROM etf_daily s JOIN etf_daily e ON e.code=s.code AND e.date=? "
            "WHERE s.date=? AND s.close > 0 AND e.close > 0",
            (end, start),
        ).fetchall()
        by_code = {
            str(row["code"]): {
                "close_start": float(row["close_start"]),
                "close_end": float(row["close_end"]),
                "return": round(float(row["close_end"]) / float(row["close_start"]) - 1, 6),
            }
            for row in rows
        }
    else:
        warnings.append("没有找到上一段调仓日")

    return {
        "mode": "closed" if is_rebalance and start else ("current" if start else "missing"),
        "start_date": start,
        "end_date": end,
        "trading_days": trading_days,
        "is_rebalance_day": is_rebalance,
        "portfolio_return": _number(portfolio_return),
        "portfolio_nav_start": _number(start_state["nav"]) if start_state is not None else None,
        "portfolio_nav_end": _number(state["nav"]),
        "by_code": by_code,
        "warnings": warnings,
    }


def strategy(now: datetime | None = None) -> dict[str, Any]:
    moment = _now(now)
    today = _today(moment)
    status_data = status(now=moment)
    rebalance = _rebalance_fields(today)

    if status_data["mode"] == "settled":
        official_data = get_allweather_api().latest_official(today)
        return {
            "mode": "official",
            "source": "official",
            "as_of": (official_data or {}).get("created_at"),
            "data": official_data,
            **rebalance,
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
                "data": payload,
                **rebalance,
            }

        macro_result = macro(now=moment)
        rankings_result = rankings(now=moment)

        def load_preview() -> dict[str, Any]:
            # 读接口不向上游抓实时价；实时版本由 CaptureIntradaySnapshot 物化。
            market = dict(macro_result["data"])
            market["live"] = False
            request = PreviewRequest.from_payloads(
                today,
                market=market,
                attack_payload=rankings_result.get("attack"),
                defense_payload=rankings_result.get("defense"),
            )
            return get_allweather_api().preview(request).to_dict()

        preview = _cached_fallback_preview(today, load_preview)
        return {
            "mode": "preview",
            "source": "preview",
            "as_of": preview.get("generated_at"),
            "data": preview,
            **rebalance,
        }

    official_data = get_allweather_api().latest_official(today)
    return {
        "mode": "official",
        "source": "official",
        "as_of": (official_data or {}).get("created_at"),
        "data": official_data,
        **rebalance,
    }


def snapshot_times(kind: str, date: str | None = None, limit: int = 240) -> dict[str, Any]:
    if kind not in today_repo.KINDS:
        raise ValueError(f"unknown kind: {kind}")
    if date:
        try:
            date = datetime.strptime(date, "%Y-%m-%d").strftime("%Y-%m-%d")
        except ValueError as exc:
            raise ValueError(f"invalid date: {date}") from exc
    conn = get_conn()
    if not date:
        latest = today_repo.latest(conn, kind)
        date = (latest or {}).get("trade_date")
    if not date:
        return {"kind": kind, "date": None, "times": []}
    return {
        "kind": kind,
        "date": date,
        "times": today_repo.times(conn, kind, date, limit=max(1, min(limit, 1000))),
    }


def legacy_snapshot(now: datetime | None = None) -> dict[str, Any]:
    """旧 /api/today 聚合接口；新前端使用上面的 section 接口。"""
    moment = _now(now)
    today = _today(moment)
    status_data = status(now=moment)
    macro_result = macro(now=moment)
    ranking_result = rankings(now=moment)
    strategy_result = strategy(now=moment)
    official_data = official(now=moment)["data"]
    conn = get_conn()

    trade_date = status_data["data_date"] or today
    market = macro_result["data"]
    rankings_payload = {
        "attack": ranking_result.get("attack"),
        "defense": ranking_result.get("defense"),
    }
    allweather = strategy_result["data"] if strategy_result["mode"] == "preview" else None
    snapshot = today_repo.latest_day(conn)
    day = snapshot if snapshot is not None and str(snapshot["trade_date"])[:10] == trade_date else None
    return {
        "today": today,
        "trade_date": trade_date,
        "dates": {
            "data_date": trade_date,
            "preview_date": (allweather or {}).get("date"),
            "official_date": status_data.get("official_date"),
        },
        "market": market,
        "rankings": rankings_payload,
        "allweather": allweather,
        "day_slot": {
            "phase": day["phase"],
            "status": day["status"],
            "event_status": day["event_status"],
            "snapshot_at": day["snapshot_at"],
            "finalized_at": day["finalized_at"],
            "settled_at": day["settled_at"],
            "last_error": day["last_error"],
        } if day is not None else None,
        "official": official_data,
        "cadence": {"ranking_sec": today_repo.RANKING_INTERVAL_SEC},
        "retention_days": today_repo.RETENTION_DAYS,
        "snapshots": {
            kind: today_repo.times(conn, kind, trade_date)
            for kind in today_repo.KINDS
        },
    }
