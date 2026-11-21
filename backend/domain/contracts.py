"""策略共享契约：策略 id、状态机和参数只在一处定义。"""
from __future__ import annotations

from domain.entities import CORE_STRATEGY, DEFENSE_STRATEGY, GATED_STRATEGY, StrategyDefinition, StrategyId

BREADTH_THRESHOLD = 0.30
CORR_CAP = 0.80
EQUITY_WEIGHT = 0.40
TREASURY_CODE = "511010"
EVALUATION_START = "2018-01-01"

STRATEGIES: dict[StrategyId, StrategyDefinition] = {
    CORE_STRATEGY.strategy_id: CORE_STRATEGY,
    GATED_STRATEGY.strategy_id: GATED_STRATEGY,
    DEFENSE_STRATEGY.strategy_id: DEFENSE_STRATEGY,
}
