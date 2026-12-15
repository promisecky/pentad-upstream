"""宏观状态分类：danger 象限叠加短期恐慌出清过滤与防御滞回，不重算宏观事实。"""

from __future__ import annotations

from app.core.contracts import PANIC_EXHAUSTION_UP_RATIO, PANIC_EXIT_UP_RATIO
from app.finance.allweather.engine.models import BEAR, BULL, DEFENSE, MacroDay


def classify_regime(macro: MacroDay | None, prev_state: str | None = None) -> str | None:
    """根据宏观事实与上一组合状态分类牛熊。

    - danger 象限（risk_condition=True）外为牛市。
    - danger 内，进攻/现金转入防御要求 up_ratio_ma10 > 35%，避免在恐慌底部新开防御。
    - 已在防御中时使用滞回阈值 30%：只有 up_ratio_ma10 <= 30%（更深恐慌）或危险解除，
      才允许在固定节点退出防御，避免 35% 边界附近来回切换。
    - 缺少过滤字段时保持原 risk_condition 口径。
    """
    if macro is None:
        return None
    if not macro.risk_condition:
        return BULL
    if macro.up_ratio_ma10 is not None:
        threshold = PANIC_EXIT_UP_RATIO if prev_state == DEFENSE else PANIC_EXHAUSTION_UP_RATIO
        if macro.up_ratio_ma10 <= threshold:
            return BULL
    return BEAR
