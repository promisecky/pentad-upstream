"""ETF 分类定义与默认规则（仅用于首次建库播种，运行期以数据库为准）。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

CATEGORIES: tuple[dict[str, str], ...] = (
    {
        "value": "industry_theme",
        "label": "行业主题",
        "description": "境内行业/主题股票型 ETF，纳入主题份额过热因子",
    },
    {
        "value": "broad",
        "label": "宽基",
        "description": "沪深300/中证500/创业板指等宽基指数 ETF",
    },
    {
        "value": "style",
        "label": "风格策略",
        "description": "红利、低波、价值、成长、指数增强等风格/策略 ETF",
    },
    {
        "value": "cross_border",
        "label": "跨境",
        "description": "港股、美股、日经等跨境 ETF",
    },
    {
        "value": "bond",
        "label": "债券",
        "description": "国债、信用债、可转债等债券型 ETF",
    },
    {
        "value": "other",
        "label": "其他",
        "description": "商品、货币及其他未归入上述类别的 ETF",
    },
)

CATEGORY_VALUES = tuple(item["value"] for item in CATEGORIES)
CATEGORY_LABELS = {item["value"]: item["label"] for item in CATEGORIES}
DEFAULT_CATEGORY = "other"
INDUSTRY_THEME = "industry_theme"

DEFAULT_CROSS_BORDER_KEYWORDS = (
    "恒生", "港股", "香港", "沪港深", "深港", "海外", "纳斯达克", "纳指",
    "标普", "日经", "东证", "日本", "法国", "德国", "美国", "中概",
    "沙特", "越南", "印度", "亚太", "韩国", "欧洲", "英国", "美股", "QDII",
)

# v6 补齐 A500/A1000/A50/中证A、科创 100/200/综指、双创50、深证50、现金流、ESG、
# 指数增强、综合指数等宽基/风格命名；裸“创业板”保留给创业板人工智能/新能源/算力等主题。
DEFAULT_BROAD_KEYWORDS = (
    "沪深300", "中证500", "中证800", "中证1000", "中证2000", "中证100", "中证A",
    "A500", "A1000", "A100", "A50",
    "上证50", "上证180", "上证380", "上证指数", "上证综指", "上证中盘", "上证中小盘",
    "超大盘", "深证50", "深证100", "深证成指", "深100", "深成", "深300",
    "创业板ETF", "创业板50", "创业板100", "创业板200", "创业板300", "创业板综",
    "创业板指", "创业板增强", "创业板价值", "创业板成长", "创业板大盘", "创业板中盘",
    "创100", "创中盘", "创业大盘", "创业综指",
    "科创板", "科创50", "科创100", "科创200", "科创综指", "科创综",
    "科创创业50", "科创创业ETF", "双创50",
    "北证50", "北证", "国证2000", "MSCI", "富时A50", "富时",
    "中小100", "中小板", "中创100", "中创400", "央视50", "北京50", "浙江100", "福建50",
    "综指",
)

DEFAULT_STYLE_KEYWORDS = (
    "等权", "180治理", "基本面", "价值", "成长", "红利", "低波", "低波动", "质量",
    "高股息", "周期", "市值百强", "现金流", "ESG", "增强", "大宗商品",
)


def default_rules() -> list[dict[str, Any]]:
    """生成首次建库时的规则建议；后续以 etf_category_rule 表为准。"""
    rules: list[dict[str, Any]] = []

    def add_many(
        keywords: Sequence[str],
        category: str,
        priority: int,
        note: str,
    ) -> None:
        for keyword in keywords:
            rules.append(
                {
                    "priority": priority,
                    "field": "name",
                    "match_type": "contains",
                    "pattern": keyword,
                    "category": category,
                    "enabled": True,
                    "note": note,
                }
            )

    add_many(DEFAULT_CROSS_BORDER_KEYWORDS, "cross_border", 10, "跨境类名称关键词")
    add_many(("债",), "bond", 20, "债券类名称关键词")
    rules.append(
        {
            "priority": 21,
            "field": "fund_type",
            "match_type": "equals",
            "pattern": "指数型-固收",
            "category": "bond",
            "enabled": True,
            "note": "固收指数型基金类型",
        }
    )
    add_many(DEFAULT_BROAD_KEYWORDS, "broad", 30, "宽基指数名称关键词")
    add_many(DEFAULT_STYLE_KEYWORDS, "style", 40, "风格/策略名称关键词")
    rules.append(
        {
            "priority": 500,
            "field": "fund_type",
            "match_type": "equals",
            "pattern": "指数型-股票",
            "category": "industry_theme",
            "enabled": True,
            "note": "股票指数型默认归入行业主题（再被更高优先级规则排除）",
        }
    )
    return rules


def _normalize_rules(rules: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    enabled = [
        rule
        for rule in rules
        if bool(rule.get("enabled", 1)) and str(rule.get("pattern") or "").strip()
    ]
    return sorted(enabled, key=lambda rule: (int(rule.get("priority") or 0), int(rule.get("id") or 0)))


def match_rule(
    rule: Mapping[str, Any],
    fund_type: str | None,
    name: str | None,
) -> bool:
    field = str(rule.get("field") or "name")
    value = name if field == "name" else fund_type
    if not value:
        return False
    pattern = str(rule.get("pattern") or "")
    if str(rule.get("match_type") or "contains") == "equals":
        return value == pattern
    return pattern in value


def classify_etf(
    fund_type: str | None,
    name: str | None,
    rules: Sequence[Mapping[str, Any]],
) -> tuple[str, Mapping[str, Any] | None]:
    """按数据库规则顺序给出分类建议；未命中任何规则归入 other。"""
    for rule in _normalize_rules(rules):
        if match_rule(rule, fund_type, name):
            return str(rule.get("category")), rule
    return DEFAULT_CATEGORY, None
