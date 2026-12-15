"""全天候日度引擎：一个组合在进攻与防御之间切换。

`step_day` 是唯一入口，按固定顺序执行：
1. 上一交易日持仓盯市到 D 收盘；
2. 读宏观判牛熊；
3. 状态机决定是否调仓、目标状态；
4. 从当日排名事实构建目标；
5. 在 D 收盘成交并生成日度记录。

所有规则都是纯函数；不读数据库、不看未来数据。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from app.finance.allweather.engine.attack import build_attack_target, equal_weights, scale_weights
from app.finance.allweather.engine.calendar import is_rebalance_node, trading_days_between
from app.finance.allweather.engine.defense import build_defense_target
from app.finance.allweather.engine.ledger import execute_close_rebalance, mark_holdings_to_close
from app.finance.allweather.engine.models import (
    ATTACK,
    BEAR,
    CASH,
    DEFENSE,
    DayFacts,
    DayResult,
    Decision,
    EngineState,
    Holding,
    Target,
)
from app.finance.allweather.engine.overlay import step_exposure
from app.finance.allweather.engine.regime import classify_regime

_DEFENSE_TARGET_STATUSES = {"ok", "defense_empty_treasury", "defense_missing_treasury"}


def decide_day(
    prev_state: EngineState,
    regime: str | None,
    is_due: bool,
) -> Decision:
    """只回答“今天是否调仓、调到什么状态”，不构建目标、不碰价格。

    is_due 是固定五日网格节点，不再使用“距上次调仓满 5 日”的滚动口径；
    防御临时切换只改变持仓，不会移动后续节点。
    """
    if regime is None:
        return Decision(prev_state.state, False, "blocked_macro_missing")

    if prev_state.state == CASH:
        if not is_due:
            return Decision(CASH, False, "initial_hold")
        return Decision(DEFENSE if regime == BEAR else ATTACK, True, "initial_buy")

    if prev_state.state == ATTACK:
        if regime == BEAR:
            return Decision(DEFENSE, True, "defense_enter")
        if is_due:
            return Decision(ATTACK, True, "attack_rotate")
        return Decision(ATTACK, False, "attack_hold")

    if prev_state.state == DEFENSE:
        if regime == BEAR:
            if is_due:
                return Decision(DEFENSE, True, "defense_rebalance")
            return Decision(DEFENSE, False, "defense_hold")
        if is_due:
            return Decision(ATTACK, True, "defense_exit")
        return Decision(DEFENSE, False, "defense_hold_bull")

    return Decision(prev_state.state, False, "blocked_unknown_state")


def build_target(
    target_state: str,
    prev_state: EngineState,
    facts: DayFacts,
    overlay_exposure: float = 1.0,
) -> Target:
    """按目标状态从当日已落库的排名事实构建权重；数据不足返回 blocked_*。"""
    if target_state == ATTACK:
        attack = facts.attack
        if attack is None:
            return Target({}, "blocked_attack_ranking_missing")
        if attack.status == "empty":
            return Target({}, "blocked_attack_ranking_empty")
        if attack.status != "ok":
            return Target({}, f"blocked_attack_ranking_{attack.status}")
        ranks = sorted(attack.ranks, key=lambda row: row.rank)
        if [row.rank for row in ranks] != list(range(1, len(ranks) + 1)):
            return Target({}, "blocked_attack_rank_gap")
        ranked = [row.code for row in ranks]
        if not ranked:
            return Target({}, "blocked_attack_ranking_empty")
        held = [holding.code for holding in prev_state.holdings]
        codes = build_attack_target(held, ranked)
        if not codes:
            return Target({}, "blocked_attack_ranking_empty")
        return Target(scale_weights(equal_weights(codes), overlay_exposure), "ok")

    if target_state == DEFENSE:
        defense = facts.defense
        candidates = defense.candidates if defense is not None else ()
        status = defense.status if defense is not None else "missing"
        target = build_defense_target(candidates, status)
        if target.status not in _DEFENSE_TARGET_STATUSES:
            return Target({}, f"blocked_{target.status}")
        return target

    if target_state == CASH:
        return Target({}, "ok")

    return Target({}, f"blocked_unknown_target_{target_state}")


def _target_has_executable_code(
    target_weights: Mapping[str, float],
    prev_state: EngineState,
    facts: DayFacts,
) -> bool:
    """目标里至少有一个能在 D 收盘建立/继续的代码，避免无价格时清空旧持仓。"""
    held = {holding.code for holding in prev_state.holdings}
    for code, weight in target_weights.items():
        if weight <= 0:
            continue
        quote = facts.quotes.get(code)
        if code in held or (quote is not None and quote.close is not None and not quote.stale):
            return True
    return False


def _data_note(facts: DayFacts, stale_prices: bool) -> str:
    notes: list[str] = []
    if facts.macro is not None and facts.macro.carried:
        notes.append("macro_carried")
    if stale_prices:
        notes.append("prices_stale")
    return ",".join(notes)


def _segment_return(nav: float, start_nav: float | None) -> float:
    if not start_nav or start_nav <= 0:
        return 0.0
    return round(nav / start_nav - 1.0, 8)


def _normalise_positions(
    positions: Sequence[Holding],
    cash_weight: float,
) -> tuple[tuple[Holding, ...], float]:
    """权重/现金固定到 8 位小数，保证全量重建和断点续跑完全一致。"""
    rounded = [
        Holding(
            code=holding.code,
            name=holding.name,
            weight=round(holding.weight, 8),
            close=holding.close,
            price_date=holding.price_date,
            entry_date=holding.entry_date,
        )
        for holding in positions
    ]
    total = sum(holding.weight for holding in rounded)
    if total > 1.0 and rounded:
        # 舍入导致的超额只从最大权重扣除，避免出现负现金。
        largest = max(range(len(rounded)), key=lambda index: rounded[index].weight)
        excess = total - 1.0
        item = rounded[largest]
        rounded[largest] = Holding(
            code=item.code,
            name=item.name,
            weight=round(max(0.0, item.weight - excess), 8),
            close=item.close,
            price_date=item.price_date,
            entry_date=item.entry_date,
        )
        total = sum(holding.weight for holding in rounded)
    cash = round(max(0.0, 1.0 - total), 8)
    return tuple(rounded), cash


def step_day(prev_state: EngineState, facts: DayFacts) -> DayResult:
    """执行一个交易日，返回可直接落库的日度结果。"""
    marked = mark_holdings_to_close(
        prev_state.holdings,
        prev_state.cash_weight,
        facts.quotes,
        facts.date,
        sleeve=prev_state.state,
    )
    nav_start = prev_state.nav
    nav = round(nav_start * (1.0 + marked.day_return), 8)
    day_return = round(nav / nav_start - 1.0, 8) if nav_start else 0.0
    contribution_sum = round(sum(row.contribution for row in marked.pnl), 8)
    overlay_exposure_start = prev_state.overlay_exposure
    next_overlay_exposure = step_exposure(overlay_exposure_start, facts.overlay_vol20)
    regime = classify_regime(facts.macro, prev_state.state)
    days_since = trading_days_between(facts.calendar, prev_state.last_rebalance_date, facts.date)
    is_due = is_rebalance_node(facts.calendar, facts.date)
    decision = decide_day(prev_state, regime, is_due)

    is_rebalance = decision.is_rebalance
    reason = decision.reason
    target: Target | None = None
    trades = ()
    turnover = 0.0
    skipped: tuple[str, ...] = ()
    data_status = "ok"
    note_parts: list[str] = [_data_note(facts, any(row.stale for row in marked.pnl))]

    if is_rebalance:
        target = build_target(
            decision.target_state, prev_state, facts, overlay_exposure=next_overlay_exposure
        )
        if target.status.startswith("blocked_"):
            is_rebalance = False
            reason = target.status
            data_status = "blocked"
        elif target.weights and not _target_has_executable_code(
            target.weights, prev_state, facts
        ):
            is_rebalance = False
            reason = "blocked_price_missing"
            data_status = "blocked"
        else:
            rebalanced = execute_close_rebalance(
                date=facts.date,
                reason=decision.reason,
                drifted=marked.drifted,
                target_weights=target.weights,
                quotes=facts.quotes,
                names=facts.names,
            )
            positions, cash_weight = _normalise_positions(
                rebalanced.positions, rebalanced.cash_weight
            )
            trades = rebalanced.trades
            turnover = round(rebalanced.turnover, 8)
            skipped = rebalanced.skipped
            if rebalanced.status != "ok" or target.status != "ok":
                data_status = "degraded"
            note_parts.append(rebalanced.note)
            note_parts.append(target.note)
            if target.status != "ok":
                note_parts.append(target.status)
            state = decision.target_state
            last_rebalance_date = facts.date
            closed_segment_return = (
                _segment_return(nav, prev_state.segment_start_nav)
                if prev_state.segment_start_date
                else None
            )
            segment_start_date = facts.date
            segment_start_nav = nav
            segment_return = 0.0

    if not is_rebalance:
        positions, cash_weight = _normalise_positions(marked.drifted, marked.cash_weight)
        state = prev_state.state
        if reason.startswith("blocked_"):
            data_status = "blocked"
        else:
            data_status = "degraded" if any(row.stale for row in marked.pnl) else "ok"
            if prev_state.state == ATTACK and positions:
                current_weight = sum(holding.weight for holding in positions)
                if abs(current_weight - next_overlay_exposure) > 1e-8 and current_weight > 1e-12:
                    scale = next_overlay_exposure / current_weight
                    target_weights = {
                        holding.code: round(holding.weight * scale, 8)
                        for holding in positions
                    }
                    rebalanced = execute_close_rebalance(
                        date=facts.date,
                        reason="overlay_adjust",
                        drifted=marked.drifted,
                        target_weights=target_weights,
                        quotes=facts.quotes,
                        names=facts.names,
                    )
                    positions, cash_weight = _normalise_positions(
                        rebalanced.positions, rebalanced.cash_weight
                    )
                    trades = rebalanced.trades
                    turnover = round(rebalanced.turnover, 8)
                    skipped = rebalanced.skipped
                    if rebalanced.status != "ok":
                        data_status = "degraded"
                    note_parts.append(rebalanced.note)
        last_rebalance_date = prev_state.last_rebalance_date
        closed_segment_return = None
        segment_start_date = prev_state.segment_start_date or facts.date
        segment_start_nav = prev_state.segment_start_nav
        segment_return = _segment_return(nav, segment_start_nav)

    data_note = ",".join(part for part in note_parts if part)
    state_after = EngineState(
        date=facts.date,
        state=state,
        holdings=positions,
        cash_weight=cash_weight,
        nav=nav,
        last_rebalance_date=last_rebalance_date,
        segment_start_date=segment_start_date,
        segment_start_nav=segment_start_nav,
        overlay_exposure=next_overlay_exposure,
    )
    return DayResult(
        date=facts.date,
        state_before=prev_state.state,
        state=state,
        regime=regime,
        is_rebalance=is_rebalance,
        reason=reason,
        last_rebalance_date=last_rebalance_date,
        days_since_rebalance=days_since,
        is_due=is_due,
        nav_start=nav_start,
        nav=nav,
        day_return=day_return,
        contribution_sum=contribution_sum,
        cash_weight_start=prev_state.cash_weight,
        segment_start_date=segment_start_date,
        segment_start_nav=segment_start_nav,
        segment_return=segment_return,
        closed_segment_return=closed_segment_return,
        cash_weight=cash_weight,
        turnover=turnover,
        positions=positions,
        pnl=marked.pnl,
        trades=trades,
        macro=facts.macro,
        data_status=data_status,
        data_note=data_note,
        qfq_revision=facts.qfq_revision,
        state_after=state_after,
        skipped=skipped,
        overlay_exposure_start=overlay_exposure_start,
        overlay_exposure=next_overlay_exposure,
        overlay_vol20=facts.overlay_vol20,
    )
