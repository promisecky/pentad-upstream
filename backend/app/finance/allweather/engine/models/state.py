"""引擎状态：进入下一个交易日前的组合快照与初始状态。"""

from __future__ import annotations

from dataclasses import dataclass

ATTACK = "attack"
DEFENSE = "defense"
CASH = "cash"
BULL = "bull"
BEAR = "bear"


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
