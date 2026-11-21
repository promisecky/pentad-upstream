"""核心实体（Phase 1）。

字段命名与 docs/architecture/entities.md 保持一致；不在这里写 SQL。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class StrategyId(str, Enum):
    CORE = "core"
    GATED = "gated"
    DEFENSE = "defense"


class Frequency(str, Enum):
    DAILY = "daily"
    WEEKLY = "weekly"


class StrategyStateKind(str, Enum):
    NORMAL = "normal"
    CASH = "cash"
    DEFENSE = "defense"


class TradeSide(str, Enum):
    BUY = "buy"
    SELL = "sell"
    HOLD = "hold"


@dataclass(frozen=True)
class MacroState:
    """一日市场状态：所有策略共享，不允许页面各自重算。"""

    signal_date: str
    hs300_close: float
    hs300_ma250: float | None
    hs300_below_ma250: bool
    breadth60: float | None
    breadth_threshold: float
    risk_condition: bool
    generated_at: str | None = None


@dataclass(frozen=True)
class CoreFactor:
    """六因子排名中的一行；Phase 1 先保留 legacy 导入字段。"""

    signal_date: str
    code: str
    rank: int
    score: float | None
    eligible: bool = True
    factors: dict[str, Any] = field(default_factory=dict)
    reason: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class DefenseFactor:
    """防御候选的一行原始指标与筛选结果。"""

    signal_date: str
    code: str
    down_capture: float | None
    down_excess: float | None
    beta60: float | None
    vol60: float | None
    dd120: float | None
    amount_yi: float | None
    hard_floor_pass: bool
    defense_score: float | None
    corr_max: float | None = None
    selected: bool = False
    selection_status: str | None = None


@dataclass(frozen=True)
class StrategyDefinition:
    strategy_id: StrategyId
    label: str
    rebalance_days: int
    top_n: int
    buffer_rank: int
    evaluation_start: str = "2018-01-01"


CORE_STRATEGY = StrategyDefinition(StrategyId.CORE, "原始策略", 5, 5, 15)
GATED_STRATEGY = StrategyDefinition(StrategyId.GATED, "年线限制", 5, 5, 15)
DEFENSE_STRATEGY = StrategyDefinition(StrategyId.DEFENSE, "策略+防御", 5, 3, 15)
