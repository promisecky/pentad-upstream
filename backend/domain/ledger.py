"""日度策略账本：把节点决策展开成每日持仓 + 原子成交。

时间口径：
- 决策日收盘：同时完成减仓/清仓和加仓/买入；
- 日度持仓快照 = 当日收盘再平衡执行完之后的余额；
- 开盘后/收盘前仍是旧持仓，用于解释当天收益。

这里不产生策略信号，只把 `strategy_holding` / `strategy_trade` 的节点语义
投影成可逐日核对、可再聚合的账本。防御周中触发同样是一条决策：
触发日收盘同时卖出旧持仓、买入防御篮子，避免买入后同日又卖出。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

EPS = 1e-9


@dataclass(frozen=True)
class LedgerDecision:
    decision_date: str
    effective_date: str
    state: str
    reason: str
    target: tuple[tuple[str, float], ...]
    sell_close: tuple[str, ...] = ()
    sell_open: tuple[str, ...] = ()
    node_date: str | None = None
    source: str = "ledger"
    kind: str = "node"


@dataclass
class LedgerResult:
    states: list[dict[str, Any]] = field(default_factory=list)
    positions_by_day: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    # 开盘成交后、收盘成交前的持仓；用于解释“当天赚亏由哪些持仓造成”。
    positions_start_by_day: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    trades: list[dict[str, Any]] = field(default_factory=list)


def _target_map(decision: LedgerDecision) -> dict[str, float]:
    return {code: float(weight) for code, weight in decision.target if float(weight) > EPS}


def _state_for_day(
    decisions: list[LedgerDecision],
    day: str,
) -> LedgerDecision | None:
    current: LedgerDecision | None = None
    for decision in decisions:
        if decision.effective_date <= day:
            current = decision
        else:
            break
    return current


def _decision_trades(current: dict[str, float], decision: LedgerDecision) -> list[dict[str, Any]]:
    """比较决策前持仓与目标，全部在决策日收盘执行。"""
    target = _target_map(decision)
    out: list[dict[str, Any]] = []

    for code in sorted(current):
        prev = current[code]
        want = target.get(code, 0.0)
        if code in decision.sell_close or code in decision.sell_open:
            delta = -prev
            timing = "close"
            trade_date = decision.decision_date
            action = "sell"
        elif want < prev - EPS:
            delta = want - prev
            trade_date = decision.decision_date
            timing = "close"
            action = "sell"
        else:
            continue
        out.append(
            {
                "trade_date": trade_date,
                "signal_date": decision.decision_date,
                "code": code,
                "action": action,
                "prev_weight": round(prev, 8),
                "target_weight": round(want, 8),
                "delta_weight": round(delta, 8),
                "timing": timing,
                "reason": decision.reason,
                "source": decision.source,
            }
        )

    for code in sorted(target):
        want = target[code]
        prev = current.get(code, 0.0)
        if code in decision.sell_close or code in decision.sell_open:
            # 决策显式卖出但目标里又出现，视为同一收盘先清后买。
            delta = want
        elif want > prev + EPS:
            delta = want - prev
        else:
            continue
        out.append(
            {
                "trade_date": decision.decision_date,
                "signal_date": decision.decision_date,
                "code": code,
                "action": "buy",
                "prev_weight": round(prev, 8),
                "target_weight": round(want, 8),
                "delta_weight": round(delta, 8),
                "timing": "close",
                "reason": decision.reason,
                "source": decision.source,
            }
        )
    return out


def _apply_open(positions: dict[str, dict[str, Any]], trade: dict[str, Any]) -> None:
    code = trade["code"]
    delta = float(trade["delta_weight"])
    if delta <= EPS:
        return
    row = positions.get(code)
    if row is None:
        positions[code] = {
            "code": code,
            "weight": round(delta, 8),
            "entry_date": trade["trade_date"],
            "signal_date": trade["signal_date"],
        }
        return
    row["weight"] = round(float(row["weight"]) + delta, 8)
    row["signal_date"] = trade["signal_date"]


def _apply_close(positions: dict[str, dict[str, Any]], trade: dict[str, Any]) -> None:
    code = trade["code"]
    delta = float(trade["delta_weight"])
    if delta >= -EPS:
        return
    row = positions.get(code)
    if row is None:
        return
    weight = round(float(row["weight"]) + delta, 8)
    if weight <= EPS:
        positions.pop(code, None)
    else:
        row["weight"] = weight
        row["signal_date"] = trade["signal_date"]


def build_ledger(
    calendar: list[str],
    decisions: list[LedgerDecision],
    *,
    end_date: str | None = None,
) -> LedgerResult:
    """按交易日展开决策；决策必须按 decision_date 升序且 effective_date 在下一决策前。"""
    ordered = sorted(decisions, key=lambda d: (d.decision_date, d.effective_date))
    result = LedgerResult()
    for index, decision in enumerate(ordered):
        if decision.effective_date <= decision.decision_date:
            raise ValueError("effective_date 必须晚于 decision_date")
        if index + 1 < len(ordered) and decision.effective_date > ordered[index + 1].decision_date:
            raise ValueError("effective_date 不能晚于下一决策日")

    # 状态：决策从 effective_date 开始生效，直到下一决策生效日。
    if ordered:
        first_effective = ordered[0].effective_date
        last_day = end_date or calendar[-1]
        for day in calendar:
            if day < first_effective or day > last_day:
                continue
            decision = _state_for_day(ordered, day)
            if decision is None:
                continue
            result.states.append(
                {
                    "date": day,
                    "state": decision.state,
                    "reason": decision.reason,
                    "decision_date": decision.decision_date,
                    "node_date": decision.node_date,
                    "source": decision.source,
                    "decision_kind": decision.kind,
                }
            )

    # 成交：逐决策比较“决策前持仓”与目标。决策前持仓等于上一决策的目标，
    # 因为上一决策的 effective_date 不晚于本决策日。
    current: dict[str, float] = {}
    all_trades: list[dict[str, Any]] = []
    for decision in ordered:
        all_trades.extend(_decision_trades(current, decision))
        current = _target_map(decision)
    result.trades = all_trades

    # 持仓：逐日先执行开盘成交，再执行收盘成交，存收盘后的余额。
    by_date: dict[str, list[dict[str, Any]]] = {}
    for trade in all_trades:
        by_date.setdefault(trade["trade_date"], []).append(trade)
    positions: dict[str, dict[str, Any]] = {}
    first_day = min((d.decision_date for d in ordered), default=calendar[0])
    last_day = end_date or calendar[-1]
    for day in calendar:
        if day < first_day or day > last_day:
            continue
        day_trades = by_date.get(day, [])
        for trade in sorted(day_trades, key=lambda t: (t["action"] != "buy", t["code"])):
            if trade.get("timing") != "open":
                continue
            if trade["action"] == "buy":
                _apply_open(positions, trade)
            else:
                _apply_close(positions, trade)
        result.positions_start_by_day[day] = [
            {**row} for row in sorted(positions.values(), key=lambda r: (-float(r["weight"]), r["code"]))
        ]
        for trade in sorted(day_trades, key=lambda t: (t["action"] != "sell", t["code"])):
            if trade.get("timing") == "open":
                continue
            if trade["action"] == "sell":
                _apply_close(positions, trade)
            else:
                _apply_open(positions, trade)
        result.positions_by_day[day] = [
            {**row} for row in sorted(positions.values(), key=lambda r: (-float(r["weight"]), r["code"]))
        ]
    return result
