"""ETF 分类维护：人工确认分类与维护数据库分类规则。"""

from __future__ import annotations

from typing import Any

from app.finance.api import MarketDataAPI


class ManageEtfCategories:
    def __init__(self, market: MarketDataAPI) -> None:
        self.market = market

    def save(self, items: list[dict[str, Any]]) -> dict[str, Any]:
        return self.market.save_etf_categories(items)

    def save_rule(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.market.save_etf_category_rule(payload)

    def delete_rule(self, rule_id: int) -> dict[str, Any]:
        return self.market.delete_etf_category_rule(rule_id)
