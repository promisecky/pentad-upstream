"""全天候今日预估输入组装：把盘中多来源数据装配成 step_day 需要的 DayFacts。

这一层只负责“取状态 + 组事实”，不执行引擎、不写数据库：
- 上一官方 checkpoint（断点连续性检查）；
- 宏观：当日已结算事实 / 盘中 projection / 最近已结算 carried；
- 排名：盘中排名 payload → AttackDay / DefenseDay；
- 行情：已落库最近收盘 + 可选的实时行情覆盖；
- 再补充交易日历、名称、复权版本以及策略层因子（overlay_vol20 / theme_risk_multiplier）。
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Any

from app.finance.allweather.data.facts import FactsRepository
from app.finance.allweather.data.store import load_checkpoint
from app.finance.allweather.engine.models import (
    AttackDay,
    AttackRank,
    DayFacts,
    DefenseCandidate,
    DefenseDay,
    EngineState,
    MacroDay,
    Quote,
    initial_state,
)
from app.finance.api import get_market_api
from app.finance.rankings.constants import CORE_ANCHOR, TREASURY_CODE


@dataclass(frozen=True)
class PreviewInput:
    """一次盘中预估所需的完整输入：状态、DayFacts 与来源元数据。"""

    state: EngineState
    facts: DayFacts
    macro_source: str
    ranking_dates: frozenset[str]
    ranking_live: bool


@dataclass(frozen=True)
class PreviewBlocked:
    """无法开始预估时的阻断信息（交易日历缺失或 checkpoint 不连续）。"""

    reason: str
    previous_day: str | None = None
    state_date: str | None = None


def build_preview_input(
    conn: sqlite3.Connection,
    day: str,
    *,
    market: dict[str, Any] | None,
    attack_payload: dict[str, Any] | None,
    defense_payload: dict[str, Any] | None,
) -> PreviewInput | PreviewBlocked:
    """主方法：读取上一官方断点 → 组装宏观/排名/行情 → 生成 DayFacts。"""
    repository = FactsRepository(conn)
    state = _load_previous_state(conn, day, repository)
    if isinstance(state, PreviewBlocked):
        return state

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
    facts = _build_day_facts(
        repository,
        day,
        macro,
        attack,
        defense,
        quotes,
    )
    return PreviewInput(
        state=state,
        facts=facts,
        macro_source=macro_source,
        ranking_dates=frozenset(item for item in (attack_date, defense_date) if item),
        ranking_live=_payload_live(attack_payload) or _payload_live(defense_payload),
    )


def _load_previous_state(
    conn: sqlite3.Connection,
    day: str,
    repository: FactsRepository,
) -> EngineState | PreviewBlocked:
    """读取上一官方 checkpoint，并校验日期与交易日历连续。"""
    calendar = repository.calendar
    if day not in calendar:
        return PreviewBlocked("blocked_calendar_missing")

    index = calendar.index(day)
    previous_day = calendar[index - 1] if index > 0 else None
    state = load_checkpoint(conn, day)
    first_day = repository.first_trading_day(CORE_ANCHOR)
    if state is None:
        if day != first_day:
            return PreviewBlocked("blocked_state_missing", previous_day=previous_day)
        return initial_state(
            overlay_exposure=repository.overlay_exposure_for_day(day)
        )
    if previous_day is not None and state.date != previous_day:
        return PreviewBlocked(
            "blocked_state_missing",
            previous_day=previous_day,
            state_date=state.date,
        )
    return state


def _build_day_facts(
    repository: FactsRepository,
    day: str,
    macro: MacroDay | None,
    attack: AttackDay,
    defense: DefenseDay,
    quotes: dict[str, Quote],
) -> DayFacts:
    """把各来源组装成纯引擎唯一认识的事实对象。"""
    return DayFacts(
        date=day,
        calendar=repository.calendar,
        macro=macro,
        attack=attack,
        defense=defense,
        quotes=quotes,
        names=repository.names,
        qfq_revision=repository.qfq_revision,
        overlay_vol20=repository.overlay_vol20(day),
        theme_risk_multiplier=repository.theme_risk_multiplier(day),
    )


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
        up_ratio_ma10 = current.get("up_ratio_ma10")
        if up_ratio_ma10 is None and latest is not None:
            up_ratio_ma10 = (
                latest["up_ratio_ma10"] if "up_ratio_ma10" in latest.keys() else None
            )
        if up_ratio_ma10 is not None:
            up_ratio_ma10 = float(up_ratio_ma10)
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
    state: EngineState,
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
