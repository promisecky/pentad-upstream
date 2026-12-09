"""策略共享契约：策略 id、状态机和参数只在一处定义。"""
from __future__ import annotations

from domains.entities import CORE_STRATEGY, DEFENSE_STRATEGY, GATED_STRATEGY, StrategyDefinition, StrategyId

BREADTH_THRESHOLD = 0.30
CORR_CAP = 0.80
EQUITY_WEIGHT = 0.40
TREASURY_CODE = "511010"
# 防御相对流动性：20 日成交额中位数 + 候选池截面中位数 + 25 万子仓位容量下限。
DEFENSE_AMOUNT_WINDOW = 20
DEFENSE_LIQUIDITY_QUANTILE = 0.50
DEFENSE_MIN_AMOUNT = 500_000.0
EVALUATION_START = "2018-01-01"

STRATEGIES: dict[StrategyId, StrategyDefinition] = {
    CORE_STRATEGY.strategy_id: CORE_STRATEGY,
    GATED_STRATEGY.strategy_id: GATED_STRATEGY,
    DEFENSE_STRATEGY.strategy_id: DEFENSE_STRATEGY,
}

BASELINE_TOP = 10  # 日度复盘的基线对照取前 10


def display_rule_version(version: str | None) -> str | None:
    """规则版本持久化标识可能仍是 core8；对外统一显示为 attack。"""
    if not version:
        return version
    return version.replace("daily-core8", "daily-attack").replace("core8", "attack")
