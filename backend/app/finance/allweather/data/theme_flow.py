"""读取 L1 ETF 份额/行情并生成行业主题份额过热 overlay 乘数。

只读 `etfs`、`etf_shares`、`etf_daily` 三张基础表；份额按系统既有时点口径
用到 T-1 日（与排名 shares_through=T-1 一致），严格因果。
"""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Sequence

from app.finance.allweather.engine.theme_overlay import (
    THEME_LOOKBACK_DAYS,
    THEME_MIN_CONSTITUENTS,
    THEME_OUTPUT_SMOOTH_DAYS,
    THEME_RANK_MIN_OBS,
    THEME_RANK_WINDOW,
    causal_percentile_ranks,
    is_industry_theme_etf,
    map_theme_rank_to_multiplier,
    smooth_theme_multipliers,
)


def _positive(value: object) -> bool:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False
    return math.isfinite(number) and number > 0.0


def build_theme_risk_multipliers(
    conn: sqlite3.Connection,
    calendar: Sequence[str],
) -> dict[str, float]:
    """按交易日历逐日生成行业/主题 ETF 份额过热乘数；数据不足日期默认 1.0。"""
    dates = [str(day)[:10] for day in calendar]
    if not dates:
        return {}
    try:
        rows = conn.execute("SELECT code, name, fund_type FROM etfs").fetchall()
    except sqlite3.Error:
        return {}
    codes = [
        str(row[0])
        for row in rows
        if is_industry_theme_etf(
            str(row[2]) if row[2] is not None else None,
            str(row[1]) if row[1] is not None else None,
        )
    ]
    if not codes:
        return {}
    placeholders = ",".join("?" for _ in codes)
    shares: dict[str, dict[str, float]] = {code: {} for code in codes}
    prices: dict[str, dict[str, float]] = {code: {} for code in codes}
    try:
        for date, code, shares_yi in conn.execute(
            f"SELECT date, code, shares_yi FROM etf_shares "
            f"WHERE code IN ({placeholders}) AND shares_yi > 0",
            codes,
        ):
            shares[str(code)][str(date)[:10]] = float(shares_yi)
        for date, code, raw_close, close in conn.execute(
            f"SELECT date, code, raw_close, close FROM etf_daily "
            f"WHERE code IN ({placeholders})",
            codes,
        ):
            day = str(date)[:10]
            if _positive(raw_close):
                prices[str(code)][day] = float(raw_close)
            elif _positive(close):
                prices[str(code)][day] = float(close)
    except sqlite3.Error:
        return {}

    # 份额滞后 1 个交易日：T 日信号用 T-1 vs T-21 份额，价格用 T-21 基期
    lag = 1
    span = THEME_LOOKBACK_DAYS
    raw_signal: list[float | None] = [None] * len(dates)
    date_index = {day: idx for idx, day in enumerate(dates)}
    data_days = [day for code in codes for day in shares[code]]
    if not data_days:
        return {}
    first_data_index = date_index.get(min(data_days))
    if first_data_index is None:
        return {}
    start_index = max(span + lag, first_data_index + span + lag)
    for index in range(start_index, len(dates)):
        current_date = dates[index - lag]
        base_date = dates[index - span - lag]
        numerator = 0.0
        denominator = 0.0
        count = 0
        for code in codes:
            shares_base = shares[code].get(base_date)
            shares_now = shares[code].get(current_date)
            price_base = prices[code].get(base_date)
            if not (
                shares_base is not None
                and shares_now is not None
                and shares_base > 0.0
                and shares_now > 0.0
                and price_base is not None
                and price_base > 0.0
            ):
                continue
            weight = shares_base * price_base
            growth = shares_now / shares_base - 1.0
            numerator += weight * growth
            denominator += weight
            count += 1
        if count >= THEME_MIN_CONSTITUENTS and denominator > 0.0:
            raw_signal[index] = numerator / denominator

    ranks = causal_percentile_ranks(
        raw_signal, window=THEME_RANK_WINDOW, min_obs=THEME_RANK_MIN_OBS
    )
    raw_multipliers = [map_theme_rank_to_multiplier(rank) for rank in ranks]
    smoothed = smooth_theme_multipliers(raw_multipliers, THEME_OUTPUT_SMOOTH_DAYS)
    return {
        day: round(max(0.0, min(1.0, float(value))), 8)
        for day, value in zip(dates, smoothed)
    }
