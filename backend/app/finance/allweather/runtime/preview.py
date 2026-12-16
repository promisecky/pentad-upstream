"""全天候今日预估：与正式日度共用 `step_day`，只读不落库。

正式日度从 settled facts 装配 DayFacts；今日预估值从盘中宏观 + 最近可用排名
装配同一份 DayFacts，因此规则完全一致，区别只在输入来源与是否写库。
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any

from app.finance.allweather import ALLWEATHER_RULE_VERSION
from app.finance.allweather.data.facts import FactsRepository
from app.finance.allweather.data.store import load_checkpoint
from app.finance.allweather.engine.models import (
    AttackDay,
    AttackRank,
    DayFacts,
    DefenseCandidate,
    DefenseDay,
    MacroDay,
    Quote,
    initial_state,
)
from app.finance.allweather.engine.step import step_day
from app.finance.allweather.reasons import reason_text, warnings_from_note
from app.finance.api import get_market_api
from app.finance.rankings.constants import CORE_ANCHOR, TREASURY_CODE


def _payload_rows(payload: dict[str, Any] | None) -> tuple[list[dict[str, Any]], str | None]:
    if not isinstance(payload, dict):
        return [], None
    inner = payload.get("payload") if isinstance(payload.get("payload"), dict) else payload
    return list(inner.get("rows") or []), str(payload.get("trade_date") or "")[:10] or None


def _payload_live(payload: dict[str, Any] | None) -> bool:
    if not isinstance(payload, dict):
        return False
    inner = payload.get("payload") if isinstance(payload.get("payload"), dict) else payload
    return bool(inner.get("live"))


def _attack_day(day: str, payload: dict[str, Any] | None) -> tuple[AttackDay, str | None]:
    rows, ranking_date = _payload_rows(payload)
    if not rows:
        return AttackDay(day, "missing"), ranking_date
    ranks = [
        AttackRank(str(row["code"]), int(row["attack_rank"]), row.get("attack_score"))
        for row in rows
        if row.get("attack_rank") is not None
    ]
    if not ranks:
        return AttackDay(day, "empty"), ranking_date
    ranks.sort(key=lambda row: row.rank)
    return AttackDay(day, "ok", tuple(ranks), ranking_date or day), ranking_date


def _defense_day(day: str, payload: dict[str, Any] | None) -> tuple[DefenseDay, str | None]:
    rows, ranking_date = _payload_rows(payload)
    if not rows:
        return DefenseDay(day, "missing"), ranking_date
    candidates: list[DefenseCandidate] = []
    for row in rows:
        if not row.get("selected"):
            continue
        vol = row.get("vol")
        if not isinstance(vol, (int, float)) or vol <= 0:
            return DefenseDay(day, "failed", (), ranking_date or day), ranking_date
        candidates.append(
            DefenseCandidate(
                code=str(row["code"]),
                rank=row.get("rank"),
                name=row.get("name"),
                score=row.get("score"),
                selected=True,
                vol=float(vol),
                theme=row.get("theme"),
            )
        )
    return DefenseDay(day, "ok" if candidates else "empty", tuple(candidates), ranking_date or day), ranking_date


def _macro_for_snapshot(
    conn: sqlite3.Connection,
    day: str,
    market: dict[str, Any] | None,
    repository: FactsRepository,
) -> tuple[MacroDay | None, str]:
    exact = conn.execute(
        "SELECT * FROM fact_macro_daily WHERE signal_date=?", (day,)
    ).fetchone()
    if exact is not None and exact["hs300_close"] is not None:
        return (
            MacroDay(
                date=day,
                risk_condition=bool(exact["risk_condition"]),
                breadth60=exact["breadth60"],
                breadth_threshold=exact["breadth_threshold"],
                up_ratio_ma10=repository.up_ratio_ma10(day),
                hs300_close=exact["hs300_close"],
                hs300_ma250=exact["hs300_ma250"],
                hs300_below_ma250=bool(exact["hs300_below_ma250"]),
            ),
            "settled",
        )

    latest = conn.execute(
        "SELECT * FROM fact_macro_daily ORDER BY signal_date DESC LIMIT 1"
    ).fetchone()
    current = market or {}
    breadth = current.get("breadth60")
    hs300 = (current.get("hs300") or {}).get("price")
    same_day = str(current.get("trade_date") or "")[:10] == day
    ma250 = latest["hs300_ma250"] if latest else None
    threshold = (latest["breadth_threshold"] if latest else None) or 0.30
    if same_day and breadth is not None and hs300 is not None and ma250 is not None:
        below = float(hs300) < float(ma250)
        current_ratio: float | None = None
        up = current.get("up")
        down = current.get("down")
        flat = current.get("flat")
        if all(isinstance(value, (int, float)) for value in (up, down, flat)):
            total = float(up) + float(down) + float(flat)
            if total > 0:
                current_ratio = round(float(up) / total, 6)
        if current_ratio is not None:
            up_ratio_ma10 = repository.projected_up_ratio_ma10(day, current_ratio)
        elif latest is not None:
            up_ratio_ma10 = repository.up_ratio_ma10(str(latest["signal_date"])[:10])
        else:
            up_ratio_ma10 = None
        return (
            MacroDay(
                date=day,
                risk_condition=bool(float(breadth) < float(threshold) and below),
                breadth60=float(breadth),
                breadth_threshold=float(threshold),
                up_ratio_ma10=up_ratio_ma10,
                hs300_close=float(hs300),
                hs300_ma250=float(ma250),
                hs300_below_ma250=below,
            ),
            "intraday_projected",
        )
    if latest is not None:
        latest_day = str(latest["signal_date"])[:10]
        return (
            MacroDay(
                date=latest_day,
                risk_condition=bool(latest["risk_condition"]),
                breadth60=latest["breadth60"],
                breadth_threshold=latest["breadth_threshold"],
                up_ratio_ma10=repository.up_ratio_ma10(latest_day),
                hs300_close=latest["hs300_close"],
                hs300_ma250=latest["hs300_ma250"],
                hs300_below_ma250=bool(latest["hs300_below_ma250"]),
                carried=True,
            ),
            "settled_carried",
        )
    return None, "missing"


def _quotes(
    repository: FactsRepository,
    day: str,
    state: Any,
    attack: AttackDay,
    defense: DefenseDay,
    *,
    fetch_live: bool,
) -> dict[str, Quote]:
    codes = {holding.code for holding in state.holdings}
    codes.update(row.code for row in attack.ranks[:15])
    codes.update(row.code for row in defense.candidates if row.selected)
    codes.add(TREASURY_CODE)
    quotes = repository.quotes_for(day, codes)
    if not fetch_live:
        return quotes
    try:
        live = get_market_api().quotes(sorted(codes), timeout=5.0)
    except Exception:  # noqa: BLE001 - 实时行情失败时退回最近收盘
        live = {}
    for code, item in (live or {}).items():
        stamp = str((item or {}).get("time") or "")
        price = (item or {}).get("price")
        if stamp.startswith(day) and price is not None and float(price) > 0:
            quotes[str(code)] = Quote(str(code), float(price), day, False)
    return quotes


def _previous_closes(
    conn: sqlite3.Connection,
    day: str,
    codes: set[str],
) -> dict[str, float]:
    if not codes:
        return {}
    previous = conn.execute("SELECT MAX(date) FROM etf_daily WHERE date < ?", (day,)).fetchone()
    if previous is None or previous[0] is None:
        return {}
    ordered = sorted(codes)
    placeholders = ",".join("?" for _ in ordered)
    rows = conn.execute(
        f"SELECT code, close FROM etf_daily WHERE date=? AND code IN ({placeholders})",
        (str(previous[0])[:10], *ordered),
    ).fetchall()
    return {str(row["code"]): float(row["close"]) for row in rows if row["close"]}


def _position_return(
    code: str,
    held_returns: dict[str, float],
    quotes: dict[str, Quote],
    previous: dict[str, float],
) -> float | None:
    if code in held_returns:
        return held_returns[code]
    quote = quotes.get(code)
    before = previous.get(code)
    if quote is None or quote.close is None or quote.stale or not before:
        return None
    return round(float(quote.close) / before - 1.0, 8)


def _blocked_payload(
    status: str,
    day: str,
    *,
    previous_day: str | None = None,
    state_date: str | None = None,
) -> dict[str, Any]:
    return {
        "status": status,
        "data_status": "blocked",
        "reason": status,
        "reason_text": reason_text(status),
        "date": day,
        "previous_state_date": previous_day,
        "previous_day": previous_day,
        "state_date": state_date,
        "facts_mode": "preview",
        "macro_source": "missing",
        "ranking_source": "missing",
        "ranking_date": None,
        "state_before": None,
        "state": None,
        "regime": None,
        "is_due": None,
        "days_since_rebalance": None,
        "is_rebalance": False,
        "nav_start": None,
        "nav": None,
        "day_return": None,
        "contribution_sum": 0.0,
        "cash_weight_start": None,
        "cash_weight": None,
        "overlay_exposure_start": None,
        "overlay_exposure": None,
        "overlay_vol20": None,
        "theme_risk_multiplier": None,
        "turnover": 0.0,
        "trade_count": 0,
        "data_note": "",
        "warnings": [],
        "skipped": [],
        "pnl": [],
        "positions": [],
        "trades": [],
        "quote_as_of": None,
        "price_mode": "carried_close",
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def _price_meta(
    quotes: dict[str, Quote],
    codes: set[str],
    day: str,
    market: dict[str, Any] | None,
) -> tuple[str | None, str]:
    selected = [quotes[code] for code in codes if code in quotes]
    same_day = [
        quote
        for quote in selected
        if quote.close is not None and quote.price_date == day and not quote.stale
    ]
    stale = [quote for quote in selected if quote.close is None or quote.price_date != day or quote.stale]
    if selected and len(same_day) == len(selected):
        mode = "intraday" if (market or {}).get("live") else "close"
    elif same_day:
        mode = "mixed"
    else:
        mode = "carried_close"
    quote_as_of = (market or {}).get("quote_as_of") if mode == "intraday" else None
    if quote_as_of is None:
        dates = [str(quote.price_date)[:10] for quote in selected if quote.price_date]
        quote_as_of = max(dates) if dates else (day if same_day else None)
    if stale and mode in {"intraday", "close", "mixed"}:
        mode = "mixed" if mode != "carried_close" else mode
    return quote_as_of, mode


def _pnl_rows(result: Any) -> list[dict[str, Any]]:
    rows = sorted(result.pnl, key=lambda row: (-row.weight_start, row.code))
    return [
        {
            "code": row.code,
            "name": row.name,
            "sleeve": row.sleeve,
            "weight_start": row.weight_start,
            "close_start": row.close_start,
            "close_end": row.close_end,
            "day_return": row.day_return,
            "contribution": row.contribution,
            "stale": bool(row.stale),
        }
        for row in rows
    ]


def build_today_preview(
    conn: sqlite3.Connection,
    day: str,
    *,
    market: dict[str, Any] | None,
    attack_payload: dict[str, Any] | None,
    defense_payload: dict[str, Any] | None,
) -> dict[str, Any]:
    """用今日快照 + 上一官方断点运行 step_day，返回可序列化预估。"""
    repository = FactsRepository(conn)
    calendar = repository.calendar
    if day not in calendar:
        return _blocked_payload("blocked_calendar_missing", day)

    index = calendar.index(day)
    previous_day = calendar[index - 1] if index > 0 else None
    state = load_checkpoint(conn, day)
    first_day = repository.first_trading_day(CORE_ANCHOR)
    if state is None:
        if day != first_day:
            return _blocked_payload("blocked_state_missing", day, previous_day=previous_day)
        state = initial_state(
            overlay_exposure=repository.overlay_exposure_for_day(day)
        )
    elif previous_day is not None and state.date != previous_day:
        return _blocked_payload(
            "blocked_state_missing",
            day,
            previous_day=previous_day,
            state_date=state.date,
        )

    macro, macro_source = _macro_for_snapshot(conn, day, market, repository)
    attack, attack_date = _attack_day(day, attack_payload)
    defense, defense_date = _defense_day(day, defense_payload)
    quotes = _quotes(
        repository,
        day,
        state,
        attack,
        defense,
        fetch_live=bool((market or {}).get("live")),
    )
    facts = DayFacts(
        date=day,
        calendar=calendar,
        macro=macro,
        attack=attack,
        defense=defense,
        quotes=quotes,
        names=repository.names,
        qfq_revision=repository.qfq_revision,
        overlay_vol20=repository.overlay_vol20(day),
        theme_risk_multiplier=repository.theme_risk_multiplier(day),
    )
    result = step_day(state, facts)
    held_returns = {row.code: row.day_return for row in result.pnl}
    return_codes = {row.code for row in result.positions} | {row.code for row in result.trades}
    previous_closes = _previous_closes(conn, day, return_codes)
    ranking_dates = {item for item in (attack_date, defense_date) if item}
    ranking_carried = bool(ranking_dates) and ranking_dates != {day}
    ranking_live = _payload_live(attack_payload) or _payload_live(defense_payload)
    note = result.data_note
    if ranking_carried:
        note = ",".join(part for part in (note, f"ranking_carried:{max(ranking_dates)}") if part)
    pnl = _pnl_rows(result)
    all_codes = (
        {row["code"] for row in pnl}
        | {row.code for row in result.positions}
        | {row.code for row in result.trades}
    )
    quote_as_of, price_mode = _price_meta(quotes, all_codes, day, market)
    stale_rows = any(row["stale"] for row in pnl) or any(
        quote.stale for code, quote in quotes.items() if code in all_codes
    )
    extra_codes = []
    if stale_rows:
        extra_codes.append("prices_stale")
    if result.skipped:
        extra_codes.append("target_price_missing")
    warnings = warnings_from_note(note, tuple(extra_codes))
    skipped = [
        {"code": code, "name": repository.names.get(code)}
        for code in result.skipped
    ]
    return {
        "status": result.data_status if result.data_status in {"blocked", "degraded"} else "ok",
        "engine_rule_version": ALLWEATHER_RULE_VERSION,
        "date": result.date,
        "previous_state_date": state.date,
        "facts_mode": "preview",
        "macro_source": macro_source,
        "ranking_source": "intraday" if ranking_live else ("carried" if ranking_carried else "settled"),
        "ranking_date": max(ranking_dates) if ranking_dates else None,
        "state_before": result.state_before,
        "state": result.state,
        "regime": result.regime,
        "is_due": result.is_due,
        "days_since_rebalance": result.days_since_rebalance,
        "is_rebalance": result.is_rebalance,
        "reason": result.reason,
        "reason_text": reason_text(result.reason),
        "nav_start": result.nav_start,
        "nav": result.nav,
        "day_return": result.day_return,
        "contribution_sum": result.contribution_sum,
        "cash_weight_start": result.cash_weight_start,
        "cash_weight": result.cash_weight,
        "overlay_exposure_start": result.overlay_exposure_start,
        "overlay_exposure": result.overlay_exposure,
        "overlay_vol20": result.overlay_vol20,
        "theme_risk_multiplier": result.theme_risk_multiplier,
        "turnover": result.turnover,
        "last_rebalance_date": result.last_rebalance_date,
        "last_rebalance_date_start": state.last_rebalance_date,
        "trade_count": len(result.trades),
        "data_status": result.data_status,
        "data_note": note,
        "warnings": warnings,
        "skipped": skipped,
        "quote_as_of": quote_as_of,
        "price_mode": price_mode,
        "pnl": pnl,
        "positions": [
            {
                "code": holding.code,
                "name": holding.name,
                "weight": holding.weight,
                "close": holding.close,
                "price_date": holding.price_date,
                "entry_date": holding.entry_date,
                "day_return": _position_return(holding.code, held_returns, quotes, previous_closes),
                "stale": holding.price_date != day,
                "sleeve": result.state,
            }
            for holding in result.positions
        ],
        "trades": [
            {
                "seq": trade.seq,
                "code": trade.code,
                "name": trade.name,
                "action": trade.action,
                "prev_weight": trade.prev_weight,
                "target_weight": trade.target_weight,
                "delta_weight": trade.delta_weight,
                "price": trade.price,
                "price_date": trade.price_date,
                "stale": bool(trade.stale),
                "reason": trade.reason,
                "reason_text": reason_text(trade.reason),
                "day_return": _position_return(trade.code, held_returns, quotes, previous_closes),
            }
            for trade in result.trades
        ],
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
