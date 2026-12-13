"""ETF 标的池的共享过滤规则。

宏观广度、进攻评分、防御篮子必须使用同一套“权益/A 股”判断，
避免三个模块各写一份正则后慢慢漂移。
"""

from __future__ import annotations

import re

EQUITY_FUND_TYPE = "指数型-股票"

# 防御/宏观口径：剔除港股、海外、QDII、商品、债券等非 A 股权益。
DEFENSIVE_EXCLUDE = re.compile(
    r"港|海外|QDII|纳斯达克|标普|恒生|日经|德国|法国|亚太|东南亚|黄金|国债|债"
)

# 进攻评分口径：只剔除港股系；黄金/债券的 fund_type 通常不是“指数型-股票”。
HK_NAME_HINTS = ("港股", "恒生", "恒指", "香港", "H股", "沪港深", "沪深港", "AH")


def is_defensive_equity(fund_type: str | None, name: str | None) -> bool:
    return fund_type == EQUITY_FUND_TYPE and not DEFENSIVE_EXCLUDE.search(name or "")


def is_a_share_equity(fund_type: str | None, name: str | None) -> bool:
    return fund_type == EQUITY_FUND_TYPE and not any(hint in (name or "") for hint in HK_NAME_HINTS)


__all__ = [
    "DEFENSIVE_EXCLUDE",
    "EQUITY_FUND_TYPE",
    "HK_NAME_HINTS",
    "is_a_share_equity",
    "is_defensive_equity",
]
