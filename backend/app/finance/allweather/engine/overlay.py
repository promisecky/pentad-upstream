"""进攻暴露的固定参数渐进式减仓 overlay。

规则：
- 以沪深300 20 日已实现年化波动率作为风险温度计；
- vol20 <= 20% 时目标进攻暴露 100%，20%~35% 线性降到 20%，>=35% 保持 20%；
- 每日最多减仓 20 个百分点，最多恢复 10 个百分点；
- T 日使用 T-1 日收盘后确定的 vol20，严格因果。
"""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Mapping, Sequence

OVERLAY_VOL_WINDOW = 20
OVERLAY_VOL_LOW = 0.20
OVERLAY_VOL_HIGH = 0.35
OVERLAY_FLOOR = 0.20
OVERLAY_MAX_DECREASE = 0.20
OVERLAY_MAX_INCREASE = 0.10
OVERLAY_DEFAULT_EXPOSURE = 1.0
TRADING_DAYS_PER_YEAR = 252.0


def target_exposure(vol20: float | None) -> float:
    """给定信号日收盘后的年化 vol20，返回次日目标进攻暴露。"""
    if vol20 is None or not math.isfinite(vol20):
        return OVERLAY_DEFAULT_EXPOSURE
    stress = (float(vol20) - OVERLAY_VOL_LOW) / (OVERLAY_VOL_HIGH - OVERLAY_VOL_LOW)
    stress = min(1.0, max(0.0, stress))
    return OVERLAY_FLOOR + (1.0 - OVERLAY_FLOOR) * (1.0 - stress)


def step_exposure(prev_exposure: float, vol20: float | None) -> float:
    """从上一日暴露按速度上限向目标暴露移动，结果固定到 8 位小数。"""
    prev = min(1.0, max(0.0, float(prev_exposure)))
    target = target_exposure(vol20)
    if target < prev:
        value = max(target, prev - OVERLAY_MAX_DECREASE)
    elif target > prev:
        value = min(target, prev + OVERLAY_MAX_INCREASE)
    else:
        value = prev
    return round(min(1.0, max(0.0, value)), 8)


def compute_vol20_series(closes: Mapping[str, float]) -> tuple[list[str], list[float]]:
    """按日期顺序计算年化 20 日已实现波动率（样本标准差 ddof=1）。

    与独立 clean-room 设计口径一致：收益按有收盘价的日期序列计算，
    每个日期只使用该日及之前的收盘价。
    """
    dates = sorted(closes)
    vols: list[float] = []
    out_dates: list[str] = []
    returns: list[float] = []
    for index in range(1, len(dates)):
        prev = closes[dates[index - 1]]
        cur = closes[dates[index]]
        returns.append(cur / prev - 1.0 if prev > 0 and cur > 0 else 0.0)
        if len(returns) >= OVERLAY_VOL_WINDOW:
            window = returns[-OVERLAY_VOL_WINDOW:]
            mean = sum(window) / OVERLAY_VOL_WINDOW
            var = sum((ret - mean) ** 2 for ret in window) / (OVERLAY_VOL_WINDOW - 1)
            vol = math.sqrt(max(var, 0.0)) * math.sqrt(TRADING_DAYS_PER_YEAR)
            out_dates.append(dates[index])
            vols.append(vol)
    return out_dates, vols


def vol20_asof(
    signal_date: str,
    vol_dates: Sequence[str],
    vols: Sequence[float],
) -> float | None:
    """返回不晚于 signal_date 的最近一个 vol20（严格只回看）。"""
    idx = bisect_right(vol_dates, signal_date) - 1
    if idx < 0:
        return None
    return vols[idx]


def build_exposure_series(
    dates: Sequence[str],
    vol_dates: Sequence[str],
    vols: Sequence[float],
) -> dict[str, float]:
    """逐日因果生成暴露序列：T 日暴露使用 T-1 收盘信号；首日默认 1.0。"""
    date_list = list(dates)
    result: dict[str, float] = {}
    prev = OVERLAY_DEFAULT_EXPOSURE
    for index, day in enumerate(date_list):
        if index == 0:
            exposure = OVERLAY_DEFAULT_EXPOSURE
        else:
            signal_date = date_list[index - 1]
            exposure = step_exposure(prev, vol20_asof(signal_date, vol_dates, vols))
        result[day] = exposure
        prev = exposure
    return result
