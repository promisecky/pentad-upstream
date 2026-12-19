"""排名与全天候共用的规则常量。

这个模块只允许依赖 core.contracts；不要 import 评分、防御、pandas 或数据库实现。
"""

from __future__ import annotations

from app.core.contracts import TREASURY_CODE

HOLD_TOP = 5
HOLD_BUFFER_RANK = 15  # 排名跌出前 15 才卖; 前 5 全换会多付约 1.1pp/年成本
REBALANCE_EVERY = 5  # 交易日; 与回测网格一致
CORE_ANCHOR = "2015-01-05"  # 换仓日网格锚点: 第 1/6/11... 个交易日

ATTACK_RULE_VERSION = "core8-t1-v13"
DEFENSE_RULE_VERSION = "defense-v6"

__all__ = [
    "ATTACK_RULE_VERSION",
    "CORE_ANCHOR",
    "DEFENSE_RULE_VERSION",
    "HOLD_BUFFER_RANK",
    "HOLD_TOP",
    "REBALANCE_EVERY",
    "TREASURY_CODE",
]
