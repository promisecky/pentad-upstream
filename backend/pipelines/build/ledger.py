"""把节点决策展开为三策略日度账本。

节点仍是唯一决策源：
- `strategy_holding` / `strategy_state` 给出每个节点的目标与状态；
- `strategy_event` 给出防御周中触发；
- 本模块只负责按“决策日收盘同时卖出和买入”投影成每日持仓与原子成交。

日度账本用于 Today / Trades / Compare；周度、月度只是读时聚合，不再单独生成。
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from datetime import date as date_cls
from typing import Any

from domains.entities import StrategyId
from domains.scoring import features
from domains.scoring.core import decisions as core_decisions
from domains.scoring.core import store as core_store
from domains.shared import cache as read_model
from domains.strategy import store as strategy_store
from domains.strategy.ledger import LedgerDecision, LedgerResult, build_ledger
from legacy.daily_review import execution
from pipelines.build import nav as ledger_nav

EPS = 1e-9
_REFRESH_LOCK = threading.Lock()
logger = logging.getLogger(__name__)


def _next_day(calendar: list[str], day: str) -> str | None:
    return execution.next_day(calendar, day)


def _equal_target(codes: list[str]) -> tuple[tuple[str, float], ...]:
    if not codes:
        return ()
    weight = round(1 / len(codes), 8)
    return tuple((code, weight) for code in codes)


def _weight_target(rows: list[dict[str, Any]]) -> tuple[tuple[str, float], ...]:
    out = []
    for row in rows:
        weight = float(row.get("weight") or 0)
        if weight > EPS:
            out.append((row["code"], round(weight, 8)))
    return tuple(out)


def _state_rows(conn: sqlite3.Connection, strategy_id: str) -> dict[str, dict[str, Any]]:
    return {
        str(row["date"])[:10]: dict(row)
        for row in conn.execute(
            "SELECT date, state, reason, node_date FROM strategy_state WHERE strategy_id=? ORDER BY date",
            (strategy_id,),
        )
    }


def _node_holdings(conn: sqlite3.Connection, strategy_id: str) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for row in conn.execute(
        "SELECT signal_date, code, weight, entry_date FROM strategy_holding "
        "WHERE strategy_id=? ORDER BY signal_date, code",
        (strategy_id,),
    ):
        out.setdefault(str(row["signal_date"])[:10], []).append(dict(row))
    return out


def _core_decisions(conn: sqlite3.Connection, calendar: list[str]) -> list[LedgerDecision]:
    picks_by_node = core_store.holdings_by_node(conn)
    plans = execution.plans(picks_by_node, core_store.pre_ranks_by_node(conn))
    out: list[LedgerDecision] = []
    for row in core_decisions.decisions(conn):
        day = row["date"]
        effective = _next_day(calendar, day)
        if effective is None:
            continue
        plan = plans.get(day) or {}
        node = row["kind"] == "node"
        out.append(
            LedgerDecision(
                decision_date=day,
                effective_date=effective,
                state="normal",
                reason=row.get("reason") or "5日节点",
                target=tuple((code, float(weight)) for code, weight in row["target"].items()),
                sell_close=tuple(plan.get("sell_close") or ()) if node else (),
                sell_open=tuple(plan.get("sell_open") or ()) if node else (),
                node_date=row.get("node_date"),
                source="ledger",
                kind=row["kind"],
            )
        )
    return out


def _state_at(states: dict[str, dict[str, Any]], day: str) -> dict[str, Any]:
    """gated 只在 core 决策日切换；override 日沿用最近一个节点的状态。"""
    latest = None
    for date in sorted(states):
        if date > day:
            break
        latest = states[date]
    return latest or {}


def _gated_decisions(
    conn: sqlite3.Connection,
    calendar: list[str],
    core_decisions: list[LedgerDecision],
) -> list[LedgerDecision]:
    states = _state_rows(conn, StrategyId.GATED.value)
    core_by_day = {d.decision_date: d for d in core_decisions}
    out: list[LedgerDecision] = []
    previous_state: str | None = None
    for day in sorted(core_by_day):
        effective = _next_day(calendar, day)
        if effective is None:
            continue
        core = core_by_day[day]
        state_row = _state_at(states, day)
        state = state_row.get("state") or "cash"
        target = core.target if state == "normal" else ()
        sell_close: tuple[str, ...] = ()
        sell_open: tuple[str, ...] = ()
        if state == "normal" and previous_state == "normal":
            sell_close, sell_open = core.sell_close, core.sell_open
        elif state == "cash" and previous_state != "cash":
            # 年线下方：节点收盘清仓，次日开始空仓。
            sell_close = tuple(code for code, _ in (out[-1].target if out else ()))
        reason = str(state_row.get("reason") or ("ma250_above" if state == "normal" else "ma250_below_cash"))
        if core.kind == "defense_exclusion" and state == "normal":
            reason = core.reason
        out.append(
            LedgerDecision(
                decision_date=day,
                effective_date=effective,
                state=state,
                reason=reason,
                target=target,
                sell_close=sell_close,
                sell_open=sell_open,
                node_date=day,
                source="ledger",
                kind=core.kind,
            )
        )
        previous_state = state
    return out


def _trigger_target(conn: sqlite3.Connection, event: dict[str, Any]) -> tuple[tuple[str, float], ...]:
    """触发日篮子：优先使用触发日买入成交；迁移数据缺失时退回首个防御节点篮子。"""
    buys = conn.execute(
        "SELECT code, weight FROM strategy_trade "
        "WHERE strategy_id=? AND signal_date=? AND action='buy' AND weight IS NOT NULL ORDER BY code",
        (StrategyId.DEFENSE.value, event["event_date"]),
    ).fetchall()
    if buys:
        return tuple((row["code"], round(float(row["weight"]), 8)) for row in buys if float(row["weight"]) > EPS)
    node = event.get("node_date")
    if not node:
        return ()
    rows = conn.execute(
        "SELECT code, weight FROM strategy_holding WHERE strategy_id=? AND signal_date=? ORDER BY code",
        (StrategyId.DEFENSE.value, node),
    ).fetchall()
    return tuple((row["code"], round(float(row["weight"]), 8)) for row in rows if float(row["weight"]) > EPS)


def _defense_decisions(
    conn: sqlite3.Connection,
    calendar: list[str],
    core_decisions: list[LedgerDecision],
) -> list[LedgerDecision]:
    states = _state_rows(conn, StrategyId.DEFENSE.value)
    holdings = _node_holdings(conn, StrategyId.DEFENSE.value)
    core_by_day = {d.decision_date: d for d in core_decisions}
    # 只有 5 日网格节点走“core 节点”分支；core 的防御强换日不是节点，
    # 若误按节点处理会用空的核心持仓把防御清仓。
    node_set = {str(row["signal_date"])[:10] for row in core_store.list_nodes(conn)}
    first_node = min(node_set) if node_set else None
    triggers = {
        str(event["event_date"])[:10]: event
        for event in strategy_store.events(conn, StrategyId.DEFENSE.value)
        if event["event_type"] == "defense_trigger"
        and first_node
        and first_node <= str(event["event_date"])[:10] <= calendar[-1]
    }
    out: list[LedgerDecision] = []
    previous_state: str | None = None
    previous_target: tuple[tuple[str, float], ...] = ()

    for day in sorted(set(core_by_day) | set(triggers)):
        effective = _next_day(calendar, day)
        if effective is None:
            continue
        if day in triggers and day not in node_set:
            state = "defense"
            target = _trigger_target(conn, triggers[day])
            reason = f"defense_trigger={day}"
            node_date = str(triggers[day].get("node_date") or "")[:10] or None
            source = "live"
            kind = "defense_trigger"
        elif day in node_set:
            core = core_by_day.get(day) or LedgerDecision(
                decision_date=day,
                effective_date=effective,
                state="normal",
                reason="5日节点",
                target=(),
                node_date=day,
            )
            state_row = states.get(day) or {}
            state = state_row.get("state") or ("defense" if day in triggers else "normal")
            target = _weight_target(holdings.get(day, [])) if state == "defense" else core.target
            if state == "normal" and previous_state == "defense":
                reason = "defense_recover"
                kind = "defense_recover"
            elif state == "normal":
                reason = "5日节点"
                kind = "node"
            else:
                raw_reason = str(state_row.get("reason") or "defense_trigger")
                trigger = raw_reason.split("=", 1)[1] if "=" in raw_reason else None
                if day in triggers or previous_state != "defense":
                    reason = raw_reason
                    kind = "defense_trigger"
                else:
                    # 已经处于防御、只是到节点做篮子再平衡，不是新触发。
                    reason = f"defense_node={trigger}" if trigger else "defense_node"
                    kind = "node"
            node_date = day
            source = "ledger"
        else:
            # core 强换日但防御未触发（数据不一致）：不生成防御决策，避免清仓。
            continue

        sell_close: tuple[str, ...] = ()
        sell_open: tuple[str, ...] = ()
        if state == "normal" and previous_state == "normal":
            core = core_by_day.get(day)
            if core is not None:
                sell_close, sell_open = core.sell_close, core.sell_open
        elif state != previous_state and previous_state is not None:
            # 进入防御或恢复：决策日收盘卖出旧篮子中不在新目标的标的；
            # 新目标保留的名字只做权重调整，不能先卖后买（防御篮子常与 core 重叠）。
            keep = {code for code, _ in target}
            sell_close = tuple(code for code, _ in previous_target if code not in keep)
        out.append(
            LedgerDecision(
                decision_date=day,
                effective_date=effective,
                state=state,
                reason=reason,
                target=target,
                sell_close=sell_close,
                sell_open=sell_open,
                node_date=node_date,
                source=source,
                kind=kind,
            )
        )
        previous_state = state
        previous_target = target

    return out

def _attach_prices(conn: sqlite3.Connection, result: LedgerResult) -> None:
    """成交价：正式账本全部按决策日收盘价；缺价留 None，不伪造。"""
    for trade in result.trades:
        field = "open" if trade.get("price_field") == "open" else "close"
        row = conn.execute(
            f"SELECT {field} FROM etf_daily WHERE code=? AND date=?",
            (trade["code"], trade["trade_date"]),
        ).fetchone()
        trade["price"] = float(row[0]) if row and row[0] is not None else None


def _fill_price_field(trades: list[dict[str, Any]]) -> None:
    """给 domain 产出的成交标注取价字段；当前执行口径为决策日收盘同时买卖。"""
    for trade in trades:
        trade["price_field"] = "close" if trade.get("timing") == "close" else "open"


def _segments(
    calendar: list[str],
    decisions: list[LedgerDecision],
    result: LedgerResult,
    nav_rows: list[dict[str, Any]],
    as_of: str,
) -> list[dict[str, Any]]:
    """段 = 相邻决策生效日之间；只用于展示聚合，不落库。"""
    nav_by_day = {str(row["date"])[:10]: row for row in nav_rows}
    out: list[dict[str, Any]] = []
    ordered = sorted(decisions, key=lambda d: (d.effective_date, d.decision_date))
    for index, decision in enumerate(ordered):
        start = decision.effective_date
        if start > as_of:
            continue
        next_start = ordered[index + 1].effective_date if index + 1 < len(ordered) else None
        end = as_of
        if next_start:
            pos = calendar.index(next_start) if next_start in calendar else len(calendar)
            end = calendar[pos - 1] if pos > 0 else next_start
        if end < start:
            continue
        before = calendar[calendar.index(start) - 1] if start in calendar and calendar.index(start) > 0 else start
        start_nav = nav_by_day.get(before, {}).get("nav")
        end_nav = nav_by_day.get(end, {}).get("nav")
        ret = (
            round(float(end_nav) / float(start_nav) - 1, 8)
            if start_nav not in (None, 0) and end_nav is not None
            else None
        )
        # 当前执行口径把一次再平衡全部放在决策日收盘；这笔再平衡属于该决策的新段。
        trades = [t for t in result.trades if t["signal_date"] == decision.decision_date]
        holdings = (
            result.positions_start_by_day.get(start)
            or result.positions_by_day.get(start)
            or result.positions_by_day.get(decision.decision_date)
            or []
        )
        end_holdings = result.positions_by_day.get(end) or []
        out.append(
            {
                "decision_date": decision.decision_date,
                "start": start,
                "end": end,
                "ongoing": next_start is None,
                "state": decision.state,
                "reason": decision.reason,
                "node_date": decision.node_date,
                "decision_kind": decision.kind,
                "return": ret,
                "return_end": None if next_start is None else end,
                "holdings": holdings,
                "end_holdings": end_holdings,
                "trades": trades,
                "trade_count": len(trades),
                "buy_count": sum(1 for t in trades if t["action"] == "buy"),
                "sell_count": sum(1 for t in trades if t["action"] == "sell"),
                "turnover": round(sum(abs(float(t.get("delta_weight") or 0)) for t in trades) / 2, 6),
            }
        )
    return out


def rebuild(conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """全量重建三策略日度账本；幂等，可每天跟随 refresh_chain 运行。"""
    from domains.shared.db import get_conn

    conn = conn or get_conn()
    strategy_store.ensure_schema(conn)
    core_store.ensure_schema(conn)
    full_calendar = features.trading_days(conn)
    as_of = conn.execute("SELECT MAX(date) FROM etf_daily").fetchone()[0]
    if not as_of:
        return {"as_of": None, "strategies": {}}
    as_of = str(as_of)[:10]
    calendar = [day for day in full_calendar if day <= as_of]

    # effective_date 用完整交易日历：最新行情日的决策已在当日收盘执行，
    # 不能因为“次日行情尚未落库”把它丢掉，否则节点日收盘后账本要晚一天才更新。
    core = [d for d in _core_decisions(conn, full_calendar) if d.decision_date <= as_of]
    gated = [d for d in _gated_decisions(conn, full_calendar, core) if d.decision_date <= as_of]
    defense = [d for d in _defense_decisions(conn, full_calendar, core) if d.decision_date <= as_of]
    counts: dict[str, Any] = {"as_of": as_of, "strategies": {}}

    for strategy_id, decisions in (
        (StrategyId.CORE.value, core),
        (StrategyId.GATED.value, gated),
        (StrategyId.DEFENSE.value, defense),
    ):
        result = build_ledger(calendar, decisions, end_date=as_of)
        _fill_price_field(result.trades)
        _attach_prices(conn, result)
        strategy_store.replace_state_daily(conn, strategy_id, result.states)
        strategy_store.replace_positions_daily(
            conn,
            strategy_id,
            [
                {**row, "date": day, "source": "ledger"}
                for day, rows in result.positions_by_day.items()
                for row in rows
            ],
        )
        strategy_store.replace_trade_ledger(conn, strategy_id, result.trades)
        # 官方 nav 与账本持仓同源：三策略都用开盘后持仓 × 当日/前日收盘复利。
        nav_start = min(result.positions_start_by_day) if result.positions_start_by_day else as_of
        nav_rows = ledger_nav.nav_from_positions(
            conn, result.positions_start_by_day, calendar, nav_start, as_of
        )
        strategy_store.replace_nav(conn, strategy_id, nav_rows)
        counts["strategies"][strategy_id] = {
            "days": len(result.positions_by_day),
            "positions": sum(len(rows) for rows in result.positions_by_day.values()),
            "trades": len(result.trades),
            "segments": len(_segments(calendar, decisions, result, nav_rows, as_of)),
        }
    counts["periods"] = {
        group: materialize_periods(conn, group) for group in ("week", "month")
    }
    read_model.bump_read_models(conn)
    return counts


def segments(
    conn: sqlite3.Connection,
    strategy_id: str,
    start: str | None = None,
    end: str | None = None,
) -> list[dict[str, Any]]:
    """读日度账本并现算段；周/月聚合同样从日度行派生。"""
    full_calendar = features.trading_days(conn)
    as_of = conn.execute("SELECT MAX(date) FROM etf_daily").fetchone()[0]
    if not as_of:
        return []
    as_of = min(str(as_of)[:10], end) if end else str(as_of)[:10]
    calendar = [day for day in full_calendar if day <= as_of]
    # 与 rebuild 同口径：最新行情日的决策也参与段计算。
    core = [d for d in _core_decisions(conn, full_calendar) if d.decision_date <= as_of]
    if strategy_id == StrategyId.CORE.value:
        decisions = core
    elif strategy_id == StrategyId.GATED.value:
        decisions = [d for d in _gated_decisions(conn, full_calendar, core) if d.decision_date <= as_of]
    else:
        decisions = [d for d in _defense_decisions(conn, full_calendar, core) if d.decision_date <= as_of]
    result = build_ledger(calendar, decisions, end_date=as_of)
    _fill_price_field(result.trades)
    _attach_prices(conn, result)
    rows = _segments(calendar, decisions, result, strategy_store.nav(conn, strategy_id), as_of)
    if start:
        rows = [row for row in rows if row["end"] >= start]
    if end:
        rows = [row for row in rows if row["start"] <= end]
    return rows


def _apply_position_trade(rows: dict[str, dict[str, Any]], trade: dict[str, Any]) -> None:
    """把一笔成交应用到临时持仓字典；start/end 快照共用。"""
    code = trade["code"]
    delta = float(trade.get("delta_weight") or 0.0)
    row = rows.get(code)
    if row is None:
        if delta <= EPS:
            return
        rows[code] = {
            "code": code,
            "weight": round(delta, 8),
            "entry_date": trade["trade_date"],
            "signal_date": trade["signal_date"],
            "source": trade.get("source", "ledger"),
        }
        return
    weight = round(float(row["weight"]) + delta, 8)
    if weight <= EPS:
        rows.pop(code, None)
        return
    row["weight"] = weight
    row["signal_date"] = trade["signal_date"]


def _snapshot(rows: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**row} for row in sorted(rows.values(), key=lambda r: (-float(r["weight"]), r["code"]))]


def daily(
    conn: sqlite3.Connection,
    strategy_id: str,
    start: str | None = None,
    end: str | None = None,
) -> list[dict[str, Any]]:
    """日度账本行：state + 开盘后/收盘后持仓 + 当日成交 + 官方日收益。"""
    states = {row["date"]: row for row in strategy_store.state_daily(conn, strategy_id, start, end)}
    # 取全量收盘持仓，保证区间首日的“开盘后持仓”能继承区间前一日的余额。
    positions = strategy_store.positions_daily(conn, strategy_id, None, end)
    trades = strategy_store.trade_ledger(conn, strategy_id, start, end)
    nav_returns = {
        str(row["date"])[:10]: row["daily_return"]
        for row in strategy_store.nav(conn, strategy_id, start, end)
    }
    by_day: dict[str, list[dict[str, Any]]] = {}
    for row in positions:
        by_day.setdefault(str(row["date"])[:10], []).append(dict(row))
    trades_by_day: dict[str, list[dict[str, Any]]] = {}
    for row in trades:
        trades_by_day.setdefault(str(row["trade_date"])[:10], []).append(dict(row))
    all_dates = sorted(set(states) | set(by_day) | set(trades_by_day))
    dates = [day for day in all_dates if (not start or day >= start) and (not end or day <= end)]

    # 收盘持仓是表里的 canonical；盘中持仓 = 上一日收盘 + 当日开盘成交。
    out: list[dict[str, Any]] = []
    previous: dict[str, dict[str, Any]] = {}
    if dates:
        before = [day for day in all_dates if day < dates[0] and by_day.get(day)]
        if before:
            previous = {row["code"]: dict(row) for row in by_day[before[-1]]}
    for day in dates:
        during = {code: dict(row) for code, row in previous.items()}
        for trade in sorted(trades_by_day.get(day, []), key=lambda t: (t["action"] != "buy", t["code"])):
            if trade.get("timing") == "open":
                _apply_position_trade(during, trade)
        positions_start = _snapshot(during)
        end_rows = by_day.get(day, [])
        if not end_rows and during:
            # 兼容旧账本没有 timing/收盘行时，用开盘后持仓推算收盘持仓。
            end = {code: dict(row) for code, row in during.items()}
            for trade in trades_by_day.get(day, []):
                if trade.get("timing") != "open":
                    _apply_position_trade(end, trade)
            end_rows = _snapshot(end)
        out.append(
            {
                "date": day,
                "state": (states.get(day) or {}).get("state"),
                "state_reason": (states.get(day) or {}).get("reason"),
                "decision_date": (states.get(day) or {}).get("decision_date"),
                "node_date": (states.get(day) or {}).get("node_date"),
                "decision_kind": (states.get(day) or {}).get("decision_kind"),
                "nav_day_return": nav_returns.get(day),
                "positions": end_rows,
                "positions_start": positions_start,
                "trades": trades_by_day.get(day, []),
            }
        )
        previous = {row["code"]: dict(row) for row in end_rows}
    return out


def _period_key(day: str, group: str) -> str:
    current = date_cls.fromisoformat(day)
    if group == "month":
        return current.strftime("%Y-%m")
    iso = current.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def _period_label(key: str, group: str) -> str:
    if group == "month":
        return key
    year, week = key.split("-W")
    return f"{year} 第{int(week)}周"


def _period_return(rows: list[dict[str, Any]]) -> float | None:
    values = [row.get("daily_return") for row in rows if row.get("daily_return") is not None]
    if not values:
        return None
    value = 1.0
    for daily_return in values:
        value *= 1 + float(daily_return)
    return round(value - 1, 8)


def _period_ledger_return(
    bucket: list[dict[str, Any]],
    prev_by_day: dict[str, str],
    prices: dict[tuple[str, str], float],
) -> float | None:
    """周/月收益：按日度账本的实际持仓权重逐日复利，和 holdings_pnl 同源。

    不能直接用 strategy_nav 的区间涨跌：周/月卡要能解释每日持仓贡献，
    必须从同一批日度持仓逐日复利，避免收益与贡献串台。
    """
    value = 1.0
    seen = 0
    for row in bucket:
        day = str(row["date"])[:10]
        prev_day = prev_by_day.get(day)
        if not prev_day:
            continue
        daily = 0.0
        for position in row.get("positions_start", []):
            weight = float(position.get("weight") or 0)
            if weight <= EPS:
                continue
            close = prices.get((position["code"], day))
            prev_close = prices.get((position["code"], prev_day))
            if close is None or prev_close in (None, 0):
                continue
            daily += weight * (float(close) / float(prev_close) - 1)
        value *= 1 + daily
        seen += 1
    return round(value - 1, 8) if seen else None


def _period_prices(
    conn: sqlite3.Connection,
    codes: set[str],
    start: str,
    end: str,
) -> dict[tuple[str, str], float]:
    wanted = sorted(codes)
    if not wanted:
        return {}
    code_marks = ",".join("?" * len(wanted))
    rows = conn.execute(
        f"SELECT code, date, close FROM etf_daily "
        f"WHERE code IN ({code_marks}) AND date BETWEEN ? AND ? AND close IS NOT NULL",
        (*wanted, start, end),
    ).fetchall()
    return {(str(row["code"]), str(row["date"])[:10]): float(row["close"]) for row in rows}


def _holding_pnl(
    bucket: list[dict[str, Any]],
    prev_by_day: dict[str, str],
    prices: dict[tuple[str, str], float],
) -> list[dict[str, Any]]:
    """按连续持仓段拆解区间贡献。

    同一只 ETF 可能在周内卖出后又买回（例如防御恢复核心、次日再触发防御）。
    这里以“仓位是否归零”为断点拆段：部分加减仓不拆，避免碎行；只有真正
    卖出到 0 再买回才产生新的一段。贡献仍按每日开盘权重 × ETF 当日涨跌，
    所以各段贡献之和与期间账本收益保持同源。
    """
    if not bucket:
        return []

    first_day = str(bucket[0]["date"])[:10]
    start_prev = prev_by_day.get(first_day)
    open_spells: dict[str, dict[str, Any]] = {}
    out: list[dict[str, Any]] = []

    def positions(row: dict[str, Any], key: str) -> dict[str, float]:
        return {
            str(position["code"]): float(position.get("weight") or 0)
            for position in row.get(key, [])
        }

    def price(code: str, day: str | None) -> float | None:
        return prices.get((code, day)) if day else None

    def open_spell(code: str, start_day: str, started_at_start: bool) -> None:
        open_spells[code] = {
            "code": code,
            "start_date": start_day,
            "start_price": price(code, start_day),
            "started_at_start": started_at_start,
            "weight_sum": 0.0,
            "days": 0,
            "contribution": 0.0,
            "compound": 1.0,
            "last_day": start_day,
            "last_weight": 0.0,
        }

    def close_spell(spell: dict[str, Any], end_day: str | None, status: str) -> None:
        days = int(spell["days"])
        weight = spell["weight_sum"] / days if days else float(spell["last_weight"])
        out.append(
            {
                "code": spell["code"],
                "weight": round(weight, 6),
                "days": days,
                "status": status,
                "start_date": spell["start_date"],
                "start_price": spell["start_price"],
                "end_date": end_day,
                "end_price": price(spell["code"], end_day),
                "return": round(float(spell["compound"]) - 1, 8) if days else 0.0,
                "contribution": round(float(spell["contribution"]), 8),
            }
        )

    for code, weight in positions(bucket[0], "positions_start").items():
        if weight > EPS:
            open_spell(code, start_prev or first_day, True)

    last_day = first_day
    for row in bucket:
        day = str(row["date"])[:10]
        last_day = day
        prev_day = prev_by_day.get(day)
        start_positions = positions(row, "positions_start")
        end_positions = positions(row, "positions")

        # 数据缺口兜底：持仓不在当日开盘快照里，说明前一日收盘前已退出。
        for code in list(open_spells):
            if code not in start_positions:
                close_spell(open_spells.pop(code), prev_day or day, "sold")
        # 异常缺口兜底：开盘有仓位但没有 open spell，按前一日收盘补开一段。
        for code, weight in start_positions.items():
            if weight > EPS and code not in open_spells:
                open_spell(code, prev_day or day, False)
                open_spells[code]["last_weight"] = weight

        for code, spell in open_spells.items():
            weight = start_positions.get(code, 0.0)
            if weight <= EPS or not prev_day:
                continue
            close = price(code, day)
            prev_close = price(code, prev_day)
            if close is None or prev_close in (None, 0):
                continue
            pct = float(close) / float(prev_close) - 1
            spell["weight_sum"] += weight
            spell["days"] += 1
            spell["contribution"] += weight * pct
            spell["compound"] *= 1 + pct
            spell["last_day"] = day
            spell["last_weight"] = weight

        # 收盘后仓位归零 = 这一段结束；新出现的代码 = 新的一段。
        for code in list(open_spells):
            if end_positions.get(code, 0.0) <= EPS:
                spell = open_spells.pop(code)
                # 期初已持有 → 已卖出；期内先买入再卖出 → 本期买入后卖出。
                close_spell(spell, day, "sold" if spell["started_at_start"] else "bought_sold")
        for code, weight in end_positions.items():
            if weight > EPS and code not in open_spells:
                open_spell(code, day, False)
                open_spells[code]["last_weight"] = weight

    for spell in open_spells.values():
        status = "held" if spell["started_at_start"] else "bought"
        close_spell(spell, last_day, status)

    out.sort(
        key=lambda row: (
            -(float(row["contribution"] or 0)),
            -float(row["weight"] or 0),
            row["code"],
            row.get("start_date") or "",
        )
    )
    return out


def _compute_summary(
    conn: sqlite3.Connection,
    group: str = "week",
    start: str | None = None,
    end: str | None = None,
) -> dict[str, Any]:
    """实时聚合：完全从日度账本与日度净值派生，不单独生成周度交易。"""
    if group not in ("week", "month"):
        raise ValueError("group 只能是 week 或 month")
    as_of = conn.execute("SELECT MAX(date) FROM etf_daily").fetchone()[0]
    if not as_of:
        return {"group": group, "as_of": None, "periods": []}
    as_of = str(as_of)[:10]
    end_day = end or as_of
    calendar = [day for day in features.trading_days(conn) if day <= end_day]
    prev_by_day = {calendar[index]: calendar[index - 1] for index in range(1, len(calendar))}
    strategies: dict[str, dict[str, dict[str, Any]]] = {}
    for sid in StrategyId:
        # start 只做展示过滤，不在周中截断首周期；物化与实时两条路径口径一致。
        rows = daily(conn, sid.value, None, end_day)
        strategy_events = strategy_store.events(conn, sid.value, None, end_day)
        buckets: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            key = _period_key(row["date"], group)
            buckets.setdefault(key, []).append(row)
        periods: dict[str, dict[str, Any]] = {}
        for key, bucket in buckets.items():
            bucket.sort(key=lambda row: row["date"])
            first, last = bucket[0], bucket[-1]
            state_changes: list[dict[str, Any]] = []
            previous_state: str | None = None
            for row in bucket:
                state = row.get("state")
                if state is None:
                    continue
                decision = row.get("decision_date") or row["date"]
                # 只展示本周内发生的切换；周初沿用的旧状态由 state_start 表示。
                if state != previous_state and decision >= first["date"]:
                    state_changes.append(
                        {
                            # 用决策日展示；实际持仓切换发生在决策日收盘。
                            "date": decision,
                            "state": state,
                            "reason": row.get("state_reason"),
                            "decision_date": row.get("decision_date"),
                        }
                    )
                previous_state = state
            # 周中触发/恢复没有当天的 state 行；把事件也并入 state_changes，
            # 否则期末持仓已经切到防御，卡片却看不到触发。
            existing_changes = {(row["date"], row["state"]) for row in state_changes}
            for event in strategy_events:
                event_date = str(event["event_date"])[:10]
                if not (first["date"] <= event_date <= last["date"]):
                    continue
                change_key = (event_date, str(event.get("to_state")))
                if change_key in existing_changes:
                    continue
                state_changes.append(
                    {
                        "date": event_date,
                        "state": event.get("to_state"),
                        "reason": event.get("event_type"),
                        "decision_date": event_date,
                    }
                )
                existing_changes.add(change_key)
            state_changes.sort(key=lambda row: (row["date"], row.get("decision_date") or row["date"]))
            # 期末状态取“最后一天收盘决策后”的状态，和 holdings_end 的收盘后余额一致。
            state_end = last.get("state")
            for change in state_changes:
                if change["date"] == last["date"]:
                    state_end = change["state"]
            trades = [trade for row in bucket for trade in row.get("trades", [])]
            codes = {
                p["code"]
                for row in bucket
                for p in [*row.get("positions_start", []), *row.get("positions", [])]
            } | {trade["code"] for trade in trades}
            price_start = prev_by_day.get(first["date"], first["date"])
            prices = _period_prices(conn, codes, price_start, last["date"])
            period_return = _period_ledger_return(bucket, prev_by_day, prices)
            holdings_pnl = _holding_pnl(bucket, prev_by_day, prices)
            contribution_sum = round(
                sum(float(row["contribution"] or 0) for row in holdings_pnl),
                8,
            )
            periods[key] = {
                "key": key,
                "label": _period_label(key, group),
                "start": first["date"],
                "end": last["date"],
                "state_start": first.get("state"),
                "state_end": state_end,
                "state_changes": state_changes,
                "return": period_return,
                "holdings_start": first.get("positions", []),
                "holdings_end": last.get("positions", []),
                "holdings_pnl": holdings_pnl,
                "contribution_sum": contribution_sum,
                "contribution_gap": (
                    round(period_return - contribution_sum, 8) if period_return is not None else None
                ),
                "trades": trades,
                "trade_count": len(trades),
                "buy_count": sum(1 for trade in trades if trade["action"] == "buy"),
                "sell_count": sum(1 for trade in trades if trade["action"] == "sell"),
                "turnover": round(sum(abs(float(trade.get("delta_weight") or 0)) for trade in trades) / 2, 6),
            }
        strategies[sid.value] = _finalize_cells(conn, periods)

    keys = sorted({key for periods in strategies.values() for key in periods})
    periods_out = []
    for key in keys:
        cells = {sid: periods[key] for sid, periods in strategies.items() if key in periods}
        if not cells:
            continue
        periods_out.append(
            {
                "key": key,
                "label": _period_label(key, group),
                "start": min(cell["start"] for cell in cells.values()),
                "end": max(cell["end"] for cell in cells.values()),
                "strategies": cells,
            }
        )
    if start:
        periods_out = [period for period in periods_out if period["end"] >= start]
    return {"group": group, "as_of": as_of, "periods": periods_out}


_PERIOD_VERSION = "v8"
_PAYLOAD_KEYS = ("state_changes", "holdings_start", "holdings_end", "holdings_pnl", "trades")


def _name_map(conn: sqlite3.Connection, codes: set[str]) -> dict[str, str]:
    if not codes:
        return {}
    marks = ",".join("?" * len(codes))
    rows = conn.execute(f"SELECT code, name FROM etfs WHERE code IN ({marks})", sorted(codes))
    return {str(code): name for code, name in rows}


def _with_names(rows: list[dict[str, Any]], names: dict[str, str]) -> list[dict[str, Any]]:
    return [{**row, "name": names.get(row["code"])} for row in rows]


def _slim_positions(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """周/月汇总只需要展示字段；日期/来源留在日度账本接口，避免重复放大载荷。"""
    return [
        {"code": row["code"], "name": row.get("name"), "weight": row["weight"], "entry_date": row.get("entry_date")}
        for row in rows
    ]


def _finalize_cells(conn: sqlite3.Connection, periods: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """按策略一次性补名称并裁剪持仓，避免每个周期单独查一次 etfs。"""
    codes: set[str] = set()
    for cell in periods.values():
        for key in ("trades", "holdings_pnl", "holdings_start", "holdings_end"):
            codes.update(row["code"] for row in cell[key])
    names = _name_map(conn, codes)
    for cell in periods.values():
        cell["trades"] = _with_names(cell["trades"], names)
        cell["holdings_pnl"] = _with_names(cell["holdings_pnl"], names)
        cell["holdings_start"] = _slim_positions(_with_names(cell["holdings_start"], names))
        cell["holdings_end"] = _slim_positions(_with_names(cell["holdings_end"], names))
    return periods


def _period_signature(conn: sqlite3.Connection) -> str:
    return f"{_PERIOD_VERSION}:{strategy_store.ledger_signature(conn)}"


def _load_materialized(
    conn: sqlite3.Connection, group: str, start: str | None
) -> dict[str, Any] | None:
    meta = strategy_store.ledger_period_meta(conn, group)
    if not meta or meta["signature"] != _period_signature(conn):
        return None
    rows = strategy_store.ledger_period_rows(conn, group, start)
    if not rows:
        return None
    as_of = conn.execute("SELECT MAX(date) FROM etf_daily").fetchone()[0]
    cells_by_key: dict[str, dict[str, dict[str, Any]]] = {}
    for row in rows:
        payload = json.loads(row["payload"])
        cell = {
            "key": row["period_key"],
            "label": row["label"],
            "start": row["start_date"],
            "end": row["end_date"],
            "state_start": row["state_start"],
            "state_end": row["state_end"],
            "state_changes": payload["state_changes"],
            "return": row["period_return"],
            "holdings_start": payload["holdings_start"],
            "holdings_end": payload["holdings_end"],
            "holdings_pnl": payload["holdings_pnl"],
            "contribution_sum": row["contribution_sum"],
            "contribution_gap": row["contribution_gap"],
            "trades": payload["trades"],
            "trade_count": row["trade_count"],
            "buy_count": row["buy_count"],
            "sell_count": row["sell_count"],
            "turnover": row["turnover"],
        }
        cells_by_key.setdefault(row["period_key"], {})[row["strategy_id"]] = cell
    # 物化表必须是完整的三策略行；缺任何一列都视为半成品缓存，回退实时重算，
    # 避免页面在重建/物化窗口读到“只有防御、原始和年线空白”的响应。
    required = {sid.value for sid in StrategyId}
    if any(set(cells) != required for cells in cells_by_key.values()):
        return None
    periods_out = []
    for key in sorted(cells_by_key):
        cells = cells_by_key[key]
        periods_out.append(
            {
                "key": key,
                "label": next(iter(cells.values()))["label"],
                "start": min(cell["start"] for cell in cells.values()),
                "end": max(cell["end"] for cell in cells.values()),
                "strategies": cells,
            }
        )
    return {
        "group": group,
        "as_of": str(as_of)[:10] if as_of else meta["as_of"],
        "periods": periods_out,
    }


def _filter_start(data: dict[str, Any], start: str | None) -> dict[str, Any]:
    if not start:
        return data
    return {**data, "periods": [period for period in data["periods"] if period["end"] >= start]}


def summary(
    conn: sqlite3.Connection,
    group: str = "week",
    start: str | None = None,
    end: str | None = None,
) -> dict[str, Any]:
    """周/月聚合：优先读物化汇总；签名失效时重算并回填，避免每次请求都全量重算。"""
    if group not in ("week", "month"):
        raise ValueError("group 只能是 week 或 month")
    if end is not None:
        return _compute_summary(conn, group, start, end)
    cached = _load_materialized(conn, group, start)
    if cached is not None:
        return cached
    with _REFRESH_LOCK:
        cached = _load_materialized(conn, group, start)
        if cached is not None:
            return cached
        data = _compute_summary(conn, group)
        try:
            materialize_periods(conn, group, data)
        except Exception:  # 写缓存失败不应阻断本次查询，退回实时结果即可
            logger.warning("账本汇总物化失败，本次返回实时结果", exc_info=True)
        return _filter_start(data, start)


def materialize_periods(
    conn: sqlite3.Connection, group: str = "week", data: dict[str, Any] | None = None
) -> int:
    """把当前全历史周/月汇总写入物化表；由每日账本重建或失效读取时调用。"""
    data = data if data is not None else _compute_summary(conn, group)
    rows = []
    for period in data["periods"]:
        for strategy_id, cell in period["strategies"].items():
            rows.append(
                {
                    "strategy_id": strategy_id,
                    "period_key": period["key"],
                    "label": period["label"],
                    "start_date": cell["start"],
                    "end_date": cell["end"],
                    "state_start": cell["state_start"],
                    "state_end": cell["state_end"],
                    "period_return": cell["return"],
                    "contribution_sum": cell["contribution_sum"],
                    "contribution_gap": cell["contribution_gap"],
                    "trade_count": cell["trade_count"],
                    "buy_count": cell["buy_count"],
                    "sell_count": cell["sell_count"],
                    "turnover": cell["turnover"],
                    "payload": json.dumps(
                        {key: cell[key] for key in _PAYLOAD_KEYS},
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                }
            )
    return strategy_store.replace_ledger_periods(conn, group, rows, _period_signature(conn), data["as_of"])
