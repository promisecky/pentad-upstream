"""全天候日度账本：盯市、权重漂移、收盘调仓与原子买卖。

时间口径：D 收盘先让上一交易日持仓赚到 D 的收益，再在 D 收盘按目标权重
生成买卖；当日收盘后持仓 = 目标。买入和卖出都不使用 D 之后的数据。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from app.finance.allweather.engine.models import (
    Holding,
    MarkResult,
    PnlRow,
    Quote,
    RebalanceResult,
    Trade,
)

EPS = 1e-8


def _quote_close(quote: Quote | None, fallback: float | None) -> tuple[float | None, str | None, bool]:
    """返回 (估值收盘, 价格日期, 是否不是当日行情)。"""
    if quote is not None and quote.close is not None:
        return quote.close, quote.price_date, quote.stale
    return fallback, None, True


def mark_holdings_to_close(
    holdings: Sequence[Holding],
    cash_weight: float,
    quotes: Mapping[str, Quote],
    date: str,
    sleeve: str = "",
) -> MarkResult:
    """用 D 收盘盯市；缺失行情按最近收盘、当日收益 0 处理，不丢持仓。"""
    rows: list[PnlRow] = []
    returns: list[tuple[Holding, float, float | None, float | None, bool]] = []
    day_return = 0.0
    for holding in holdings:
        close_end, price_date, stale = _quote_close(quotes.get(holding.code), holding.close)
        close_start = holding.close
        ret = (
            0.0
            if close_start is None or close_end is None or close_start <= 0
            else close_end / close_start - 1.0
        )
        contribution = holding.weight * ret
        day_return += contribution
        stale = stale or price_date is None or price_date != date
        rows.append(
            PnlRow(
                date=date,
                code=holding.code,
                name=holding.name,
                weight_start=holding.weight,
                close_start=close_start,
                close_end=close_end,
                day_return=ret,
                contribution=contribution,
                stale=stale,
                sleeve=sleeve,
            )
        )
        returns.append((holding, ret, close_end, price_date, stale))

    denominator = 1.0 + day_return
    drifted: list[Holding] = []
    for holding, ret, close_end, price_date, _stale in returns:
        weight = holding.weight * (1.0 + ret) / denominator if denominator > 0 else 0.0
        drifted.append(
            Holding(
                code=holding.code,
                name=holding.name,
                weight=weight,
                close=close_end,
                price_date=price_date or holding.price_date,
                entry_date=holding.entry_date,
            )
        )
    cash_after = cash_weight / denominator if denominator > 0 else 0.0
    return MarkResult(
        day_return=day_return,
        cash_weight=cash_after,
        pnl=tuple(rows),
        drifted=tuple(drifted),
    )


def _executable_target(
    target_weights: Mapping[str, float],
    drifted: Sequence[Holding],
    quotes: Mapping[str, Quote],
) -> tuple[dict[str, float], set[str]]:
    """过滤无法在 D 收盘成交的买入；卖出允许使用最近收盘。

    返回 (可执行目标权重, 被跳过的代码集合)。新增买入必须 D 有真实行情；
    已持有代码的加仓在缺行情时退回原权重，减仓/卖出仍可按最近收盘执行。
    """
    prev = {holding.code: holding for holding in drifted}
    executable: dict[str, float] = {}
    skipped: set[str] = set()
    for code, target_weight in target_weights.items():
        quote = quotes.get(code)
        has_today = quote is not None and quote.close is not None and not quote.stale
        old = prev.get(code)
        if has_today:
            executable[code] = float(target_weight)
            continue
        if old is None:
            skipped.add(code)
            continue
        # 不能加仓；减仓/清仓按最近收盘处理。
        executable[code] = min(float(target_weight), old.weight)
    # 已持有但不在目标里的代码：卖出（价格用最近收盘）。
    for code in prev:
        executable.setdefault(code, 0.0)
    return executable, skipped


def build_trades_to_target(
    *,
    date: str,
    reason: str,
    drifted: Sequence[Holding],
    executable_weights: Mapping[str, float],
    quotes: Mapping[str, Quote],
    names: Mapping[str, str | None],
) -> tuple[Trade, ...]:
    prev = {holding.code: holding for holding in drifted}
    codes = set(prev) | set(executable_weights)
    drafts: list[Trade] = []
    for code in codes:
        old = prev.get(code)
        prev_weight = old.weight if old is not None else 0.0
        target_weight = float(executable_weights.get(code, 0.0))
        delta = target_weight - prev_weight
        if abs(delta) < EPS:
            continue
        quote = quotes.get(code)
        if delta > 0:
            # 目标里的新增/加仓理论上已由 _executable_target 过滤过；这里再守一次。
            if quote is None or quote.close is None or quote.stale:
                continue
            price = quote.close
            price_date = quote.price_date
            stale = False
        else:
            if quote is not None and quote.close is not None:
                price = quote.close
                price_date = quote.price_date
                stale = quote.stale
            else:
                price = old.close if old is not None else None
                price_date = old.price_date if old is not None else None
                stale = True
        drafts.append(
            Trade(
                date=date,
                seq=0,
                code=code,
                name=names.get(code) or (old.name if old is not None else None),
                action="buy" if delta > 0 else "sell",
                prev_weight=prev_weight,
                target_weight=target_weight,
                delta_weight=delta,
                price=price,
                price_date=price_date,
                stale=stale,
                reason=reason,
            )
        )
    drafts.sort(key=lambda trade: (0 if trade.action == "sell" else 1, trade.code))
    return tuple(
        Trade(
            date=trade.date,
            seq=index,
            code=trade.code,
            name=trade.name,
            action=trade.action,
            prev_weight=trade.prev_weight,
            target_weight=trade.target_weight,
            delta_weight=trade.delta_weight,
            price=trade.price,
            price_date=trade.price_date,
            stale=trade.stale,
            reason=trade.reason,
        )
        for index, trade in enumerate(drafts, 1)
    )


def execute_close_rebalance(
    *,
    date: str,
    reason: str,
    drifted: Sequence[Holding],
    target_weights: Mapping[str, float],
    quotes: Mapping[str, Quote],
    names: Mapping[str, str | None],
) -> RebalanceResult:
    """在 D 收盘把漂移后的持仓换到目标，返回收盘后持仓/交易/现金。"""
    executable, skipped = _executable_target(target_weights, drifted, quotes)
    prev = {holding.code: holding for holding in drifted}
    positions: list[Holding] = []
    for code, weight in sorted(executable.items()):
        if weight <= EPS:
            continue
        quote = quotes.get(code)
        has_today = quote is not None and quote.close is not None and not quote.stale
        old = prev.get(code)
        if has_today:
            close = quote.close
            price_date = quote.price_date
        else:
            close = old.close if old is not None else None
            price_date = old.price_date if old is not None else None
        positions.append(
            Holding(
                code=code,
                name=names.get(code) or (old.name if old is not None else None),
                weight=float(weight),
                close=close,
                price_date=price_date,
                entry_date=old.entry_date if old is not None else date,
            )
        )
    total = sum(holding.weight for holding in positions)
    cash_weight = max(0.0, 1.0 - total)
    trades = build_trades_to_target(
        date=date,
        reason=reason,
        drifted=drifted,
        executable_weights=executable,
        quotes=quotes,
        names=names,
    )
    turnover = sum(abs(trade.delta_weight) for trade in trades) / 2
    notes = []
    if skipped:
        notes.append("target_price_missing")
    return RebalanceResult(
        positions=tuple(positions),
        trades=trades,
        cash_weight=cash_weight,
        turnover=turnover,
        status="degraded" if skipped else "ok",
        note=",".join(notes),
        skipped=tuple(sorted(skipped)),
    )
