"""日频执行引擎（防御策略最小闭环）。

周三/节点只是“决策检查点”，不是持有承诺：
- 正常持有 core；
- 任一交易日收盘 risk 成立 → 当天收盘结束 core 段，下一交易日开始 defense 段；
- defense 锁到下一个节点；
- 节点 risk 解除 → 恢复 core；
- 节点仍 risk → defense 继续。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from domains.entities import StrategyStateKind


@dataclass
class Holding:
    code: str
    weight: float


@dataclass
class Segment:
    state: StrategyStateKind
    start: str
    end: str | None
    holdings: list[Holding] = field(default_factory=list)


@dataclass
class ExecutionResult:
    segments: list[Segment]
    nav: list[tuple[str, float]]
    trigger_date: str | None = None
    recover_date: str | None = None


def _close(prices: dict[str, dict[str, float]], code: str, day: str) -> float | None:
    return (prices.get(code) or {}).get(day)


def _daily_return(
    prices: dict[str, dict[str, float]],
    holdings: list[Holding],
    prev: str,
    day: str,
) -> float:
    num = den = 0.0
    for h in holdings:
        p0, p1 = _close(prices, h.code, prev), _close(prices, h.code, day)
        if p0 and p1:
            num += h.weight * (p1 / p0 - 1)
            den += h.weight
    return num / den if den else 0.0


def run_defense(
    dates: list[str],
    *,
    node_dates: set[str],
    risk: dict[str, bool],
    core_by_node: dict[str, list[Holding]],
    defense_by_node: dict[str, list[Holding]],
    prices: dict[str, dict[str, float]],
    defense_by_day: dict[str, list[Holding]] | None = None,
    cost: float = 0.0,
) -> ExecutionResult:
    """按日推进持仓；返回真实段落与净值，供节点/历史展示对账。

    defense_by_day 是周中触发日的防御篮子（只能用触发日及之前的数据算出）。
    缺失时不能回退到“下一节点”的篮子，否则会把未来选股用到触发日。
    """
    if not dates:
        return ExecutionResult([], [])
    state = StrategyStateKind.NORMAL
    holdings: list[Holding] = []
    segments: list[Segment] = []
    active_segment: Segment | None = None
    nav = 1.0
    nav_points: list[tuple[str, float]] = []
    trigger_date = recover_date = None

    def open_segment(day: str, state_value: StrategyStateKind, target: list[Holding]) -> None:
        nonlocal active_segment
        active_segment = Segment(state=state_value, start=day, end=None, holdings=list(target))
        segments.append(active_segment)

    def close_segment(day: str) -> None:
        nonlocal active_segment
        if active_segment is not None:
            active_segment.end = day
            active_segment = None

    def target_for_node(day: str, state_value: StrategyStateKind) -> list[Holding]:
        if state_value == StrategyStateKind.DEFENSE:
            if day in defense_by_node:
                return defense_by_node[day]
            # 周中触发: 只允许用触发日当天的篮子; 没有就空仓, 绝不借用下一节点。
            if defense_by_day is not None:
                return defense_by_day.get(day, [])
            return []
        return core_by_node.get(day, [])

    for i, day in enumerate(dates):
        if i > 0:
            nav *= 1 + _daily_return(prices, holdings, dates[i - 1], day)
        nav_points.append((day, round(nav, 8)))

        if active_segment is None:
            # 第一天/恢复后：以当前节点或当前状态开段。
            if day in node_dates:
                holdings = target_for_node(day, state)
                open_segment(day, state, holdings)
            elif state == StrategyStateKind.NORMAL:
                # 节点前没有目标，保持现金。
                holdings = []
                open_segment(day, state, holdings)
            else:
                holdings = target_for_node(day, state)
                open_segment(day, state, holdings)

        # 收盘决策：节点恢复；或周中触发。
        if day in node_dates and state == StrategyStateKind.DEFENSE and not risk.get(day, False):
            close_segment(day)
            state = StrategyStateKind.NORMAL
            holdings = target_for_node(day, state)
            nav *= 1 - cost
            recover_date = day
            open_segment(day, state, holdings)
        elif state == StrategyStateKind.NORMAL and risk.get(day, False):
            close_segment(day)
            state = StrategyStateKind.DEFENSE
            holdings = target_for_node(day, state)
            nav *= 1 - cost
            trigger_date = day
            open_segment(day, state, holdings)
        elif day in node_dates:
            holdings = target_for_node(day, state)
            if active_segment is not None:
                active_segment.holdings = list(holdings)

    if active_segment is not None:
        active_segment.end = dates[-1]
    return ExecutionResult(segments=segments, nav=nav_points, trigger_date=trigger_date, recover_date=recover_date)
