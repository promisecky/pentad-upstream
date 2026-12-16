"""行业/主题 ETF 份额申购潮的结构性过热 overlay（v5）。

规则（与 clean-room 冻结口径一致，唯一变化是份额数据按系统既有口径滞后 1 个交易日）：
- 识别境内行业/主题股票型 ETF（按名称关键词动态分类，不写死代码列表）；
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

# 跨境类：即使 fund_type 被归入股票型也排除
EXCLUDE_CROSS_BORDER = (
    "恒生", "港股", "香港", "沪港深", "深港", "海外", "纳斯达克", "纳指",
    "标普", "日经", "东证", "日本", "法国", "德国", "美国", "中概",
    "沙特", "越南", "印度", "亚太", "韩国", "欧洲", "英国", "美股", "QDII",
)

# 宽基与风格类：宽基指数、区域宽基、等权、红利/低波/价值/成长/质量等
EXCLUDE_BROAD_STYLE = (
    "沪深300", "中证500", "中证800", "中证1000", "中证2000",
    "上证50", "上证180", "上证380", "上证指数", "上证中盘", "上证中小盘",
    "超大盘", "深证100", "深证成指", "深100", "深成", "深300",
    "创业板", "创100", "创中盘", "创业大盘", "科创50", "北证50",
    "中证A100", "A100", "中证100", "MSCI", "富时A50", "国证2000",
    "中小100", "中小板", "中创100", "中创400",
    "等权", "180治理", "央视50", "基本面", "价值", "成长", "红利",
    "低波", "低波动", "质量", "高股息", "周期", "市值百强",
    "北京50", "浙江100", "福建50", "大宗商品",
)


def is_industry_theme_etf(fund_type: str | None, name: str | None) -> bool:
    """判断是否为境内行业/主题股票型 ETF（只使用库内类型与名称）。"""
    if fund_type != "指数型-股票":
        return False
    text = name or ""
    if any(keyword in text for keyword in EXCLUDE_CROSS_BORDER):
        return False
    if any(keyword in text for keyword in EXCLUDE_BROAD_STYLE):
        return False
    return True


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
    """因果滚动分位：当前值在最近 window 个完整有效观测中的占比（含当日）。"""
    ranks: list[float | None] = [None] * len(values)
    for index, value in enumerate(values):
        if value is None:
            continue
        start = index - window + 1
        if start < 0:
            continue
        window_values = values[start : index + 1]
        if any(item is None for item in window_values):
            continue
        valid = [item for item in window_values if item is not None]
        if len(valid) < min_obs:
            continue
        ranks[index] = sum(1 for item in valid if item <= value) / float(len(valid))
    return ranks
