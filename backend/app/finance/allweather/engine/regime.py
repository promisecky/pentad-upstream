"""宏观状态分类：只读 fact_macro_daily 的 risk_condition，不重算广度。"""

from __future__ import annotations

from app.finance.allweather.engine.models import BEAR, BULL, MacroDay


def classify_regime(macro: MacroDay | None) -> str | None:
    """risk_condition=True 为熊市；没有宏观事实时返回 None，由引擎保持原状态。"""
    if macro is None:
        return None
    return BEAR if macro.risk_condition else BULL
