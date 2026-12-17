"""引擎输入事实：一个交易日 D 的行情、宏观与排名快照。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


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
