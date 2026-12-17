"""行业/主题 ETF 份额申购潮的结构性过热 overlay（v5 引入，v6 修复分类与分位）。

规则（与 clean-room 冻结口径一致，唯一变化是份额数据按系统既有口径滞后 1 个交易日）：
- 识别境内行业/主题股票型 ETF：池由数据库 `etf_category` 中已确认的
  `industry_theme` 标签决定，分类规则也存于数据库（不再写死代码列表）；
- 在 T 日收盘，使用 T-1 与 T-21 的份额、T-21 的价格基期权重，计算 20 日规模加权
  总份额增长率；
- 对指标做 250 个交易日因果滚动分位；历史不足 250 个有效观测或有效成分 < 10 时
  默认 multiplier=1.0；
- 分位 <= 0.80 时保持 1.0，高于 0.80 线性降至下限 0.50；
- 对 multiplier 再取 3 个交易日因果尾随均值，平滑输出给固定 5 日进攻节点使用。
"""

from __future__ import annotations

from collections.abc import Sequence

THEME_LOOKBACK_DAYS = 20
THEME_RANK_WINDOW = 250
THEME_RANK_MIN_OBS = 250
THEME_MIN_CONSTITUENTS = 10
THEME_RANK_CUTOFF = 0.80
THEME_MULTIPLIER_FLOOR = 0.50
THEME_OUTPUT_SMOOTH_DAYS = 3


def map_theme_rank_to_multiplier(rank: float | None) -> float:
    """将分位映射为原始 multiplier：前 20% 不罚分，过热区间线性降至 0.50。"""
    if rank is None:
        return 1.0
    if rank <= THEME_RANK_CUTOFF:
        return 1.0
    position = (rank - THEME_RANK_CUTOFF) / (1.0 - THEME_RANK_CUTOFF)
    raw = 1.0 - (1.0 - THEME_MULTIPLIER_FLOOR) * position
    return max(THEME_MULTIPLIER_FLOOR, min(1.0, raw))


def smooth_theme_multipliers(
    raw_multipliers: Sequence[float],
    window: int = THEME_OUTPUT_SMOOTH_DAYS,
) -> list[float]:
    """因果尾随均值平滑：只用 <= T 的原始 multiplier。"""
    smoothed: list[float] = []
    running_sum = 0.0
    for index, value in enumerate(raw_multipliers):
        running_sum += value
        if index >= window:
            running_sum -= raw_multipliers[index - window]
        smoothed.append(running_sum / float(min(index + 1, window)))
    return smoothed


def causal_percentile_ranks(
    values: Sequence[float | None],
    window: int = THEME_RANK_WINDOW,
    min_obs: int = THEME_RANK_MIN_OBS,
) -> list[float | None]:
    """因果滚动分位：当前值在最近 window 个有效观测中的占比（含当日）。

    个别日期缺失（None）时跳过并向前补足有效观测，避免单日数据缺口让信号
    静默失效 250 个交易日；有效观测仍不足 min_obs 时返回 None。
    """
    ranks: list[float | None] = [None] * len(values)
    for index, value in enumerate(values):
        if value is None:
            continue
        observed: list[float] = []
        position = index
        while position >= 0 and len(observed) < window:
            item = values[position]
            if item is not None:
                observed.append(item)
            position -= 1
        if len(observed) < min_obs:
            continue
        ranks[index] = sum(1 for item in observed if item <= value) / float(len(observed))
    return ranks


def theme_risk_multipliers_from_growth(
    growth: Sequence[float | None],
    *,
    rank_window: int = THEME_RANK_WINDOW,
    rank_min_obs: int = THEME_RANK_MIN_OBS,
    smooth_days: int = THEME_OUTPUT_SMOOTH_DAYS,
) -> list[float]:
    """策略层：把宏观事实中的原始份额增长率转换为过热结构乘数（0.5~1.0）。

    这里集中承载策略参数（分位窗口、观测下限、阈值映射、平滑天数）；
    宏观事实层只保存原始 `theme_share_growth20`，不混入参数化结果。
    """
    ranks = causal_percentile_ranks(growth, window=rank_window, min_obs=rank_min_obs)
    raw = [map_theme_rank_to_multiplier(rank) for rank in ranks]
    smoothed = smooth_theme_multipliers(raw, smooth_days)
    return [round(max(0.0, min(1.0, float(value))), 8) for value in smoothed]
