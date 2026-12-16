"""全天候日度引擎的数据结构：事实输入、引擎状态、单日结果。

这一层不读数据库、不依赖 FastAPI；pipeline 负责把 SQL 行装配成这些对象。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

ATTACK = "attack"
DEFENSE = "defense"
CASH = "cash"
BULL = "bull"
BEAR = "bear"


@dataclass(frozen=True)
class Quote:
    """某只 ETF 在计算日的收盘快照；price_date < date 时 stale=True。"""

    code: str
    close: float | None
    price_date: str | None
    stale: bool


@dataclass(frozen=True)
class MacroDay:
    """fact_macro_daily 的引擎视图。carried=True 表示当日缺失、沿用最近确认值。"""

    date: str
    risk_condition: bool
    breadth60: float | None = None
    breadth_threshold: float | None = None
    up_ratio_ma10: float | None = None
    hs300_close: float | None = None
    hs300_ma250: float | None = None
    hs300_below_ma250: bool | None = None
    carried: bool = False


@dataclass(frozen=True)
class AttackRank:
    code: str
    rank: int
    score: float | None = None


@dataclass(frozen=True)
class AttackDay:
    """当日进攻排名事实。status: ok / empty / missing / failed。"""

    date: str
    status: str
    ranks: tuple[AttackRank, ...] = ()
    data_through: str | None = None


@dataclass(frozen=True)
class DefenseCandidate:
    """防御排名明细中的一行；selected 是最终入选 top3 的标记。"""

    code: str
    rank: int | None
    name: str | None
    score: float | None
    selected: bool
    vol: float | None = None
    theme: str | None = None


@dataclass(frozen=True)
class DefenseDay:
    """当日防御排名事实。status: ok / empty / missing / failed。"""

    date: str
    status: str
    candidates: tuple[DefenseCandidate, ...] = ()
    data_through: str | None = None


@dataclass(frozen=True)
class Holding:
    """收盘后的持仓权重；close 是最后一次有效估值收盘。"""

    code: str
    name: str | None
    weight: float
    close: float | None
    price_date: str | None
    entry_date: str | None = None


@dataclass(frozen=True)
class EngineState:
    """进入下一个交易日前的组合状态。"""

    date: str | None
    state: str
    holdings: tuple[Holding, ...]
    cash_weight: float
    nav: float
    last_rebalance_date: str | None
    segment_start_date: str | None
    segment_start_nav: float
    overlay_exposure: float = 1.0


def initial_state(overlay_exposure: float = 1.0) -> EngineState:
    return EngineState(
        date=None,
        state=CASH,
        holdings=(),
        cash_weight=1.0,
        nav=1.0,
        last_rebalance_date=None,
        segment_start_date=None,
        segment_start_nav=1.0,
        overlay_exposure=min(1.0, max(0.0, float(overlay_exposure))),
    )


@dataclass(frozen=True)
class DayFacts:
    """一个交易日 D 的全部输入事实；engine 不再访问数据库。"""

    date: str
    calendar: tuple[str, ...]
    macro: MacroDay | None
    attack: AttackDay | None
    defense: DefenseDay | None
    quotes: Mapping[str, Quote]
    names: Mapping[str, str | None]
    qfq_revision: str | None = None
    overlay_vol20: float | None = None
    theme_risk_multiplier: float = 1.0


@dataclass(frozen=True)
class PnlRow:
    date: str
    code: str
    name: str | None
    weight_start: float
    close_start: float | None
    close_end: float | None
    day_return: float
    contribution: float
    stale: bool = False
    sleeve: str = ""


@dataclass(frozen=True)
class Trade:
    date: str
    seq: int
    code: str
    name: str | None
    action: str  # buy / sell
    prev_weight: float
    target_weight: float
    delta_weight: float
    price: float | None
    price_date: str | None
    stale: bool
    reason: str


@dataclass(frozen=True)
class MarkResult:
    day_return: float
    cash_weight: float
    pnl: tuple[PnlRow, ...]
    drifted: tuple[Holding, ...]


@dataclass(frozen=True)
class Decision:
    target_state: str
    is_rebalance: bool
    reason: str


@dataclass(frozen=True)
class Target:
    weights: Mapping[str, float]
    status: str = "ok"
    note: str = ""


@dataclass(frozen=True)
class RebalanceResult:
    positions: tuple[Holding, ...]
    trades: tuple[Trade, ...]
    cash_weight: float
    turnover: float
    status: str = "ok"
    note: str = ""
    skipped: tuple[str, ...] = ()


@dataclass(frozen=True)
class DayResult:
    date: str
    state_before: str
    state: str
    regime: str | None
    is_rebalance: bool
    reason: str
    last_rebalance_date: str | None
    days_since_rebalance: int | None
    is_due: bool
    nav_start: float
    nav: float
    day_return: float
    contribution_sum: float
    cash_weight_start: float
    segment_start_date: str | None
    segment_start_nav: float
    segment_return: float
    closed_segment_return: float | None
    cash_weight: float
    turnover: float
    positions: tuple[Holding, ...]
    pnl: tuple[PnlRow, ...]
    trades: tuple[Trade, ...]
    macro: MacroDay | None
    data_status: str
    data_note: str
    qfq_revision: str | None
    state_after: EngineState
    skipped: tuple[str, ...] = ()
    extras: Mapping[str, float] = field(default_factory=dict)
    overlay_exposure_start: float = 1.0
    overlay_exposure: float = 1.0
    overlay_vol20: float | None = None
    theme_risk_multiplier: float = 1.0
