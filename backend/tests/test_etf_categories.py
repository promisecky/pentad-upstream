"""ETF 分类数据库管理：首次播种、待标记发现、人工确认与规则维护。"""

from __future__ import annotations

import sqlite3

from app.composition import ensure_schemas
from app.finance.marketdata.categories import default_rules
from app.finance.marketdata.repositories import categories as repo


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    ensure_schemas(conn)
    return conn


def test_bootstrap_marks_existing_and_new_etf_stays_unmarked() -> None:
    conn = _conn()
    with conn:
        conn.executemany(
            "INSERT INTO etfs (code, name, fund_type, status) VALUES (?, ?, ?, 'active')",
            [
                ("512480", "半导体ETF", "指数型-股票"),
                ("510300", "沪深300ETF", "指数型-股票"),
                ("513130", "恒生科技ETF", "指数型-股票"),
            ],
        )
    result = repo.bootstrap_if_needed(conn)
    assert result["bootstrapped"] == 3
    assert result["already"] is False
    categories = {
        row["code"]: row["category"]
        for row in repo.list_categories(conn=conn, state="all")["rows"]
    }
    assert categories == {
        "512480": "industry_theme",
        "510300": "broad",
        "513130": "cross_border",
    }

    with conn:
        conn.execute(
            "INSERT INTO etfs (code, name, fund_type, status) VALUES "
            "('159999', '新发算力ETF', '指数型-股票', 'active')"
        )
    data = repo.list_categories(conn=conn, state="all")
    assert data["summary"]["unmarked"] == 1
    assert data["summary"]["confirmed"] == 3
    pending = repo.list_categories(conn=conn, state="unmarked")["rows"]
    assert [row["code"] for row in pending] == ["159999"]
    assert pending[0]["category"] is None
    assert pending[0]["suggested_category"] == "industry_theme"
    assert pending[0]["suggested_pattern"] == "指数型-股票"

    # 再次启动不会自动把新 ETF 标记掉
    again = repo.bootstrap_if_needed(conn)
    assert again["already"] is True
    assert repo.summary(conn)["unmarked"] == 1
    conn.close()


def test_empty_db_does_not_mark_bootstrapped() -> None:
    conn = _conn()
    first = repo.bootstrap_if_needed(conn)
    assert first["already"] is False
    with conn:
        conn.execute(
            "INSERT INTO etfs (code, name, fund_type, status) VALUES "
            "('512480', '半导体ETF', '指数型-股票', 'active')"
        )
    second = repo.bootstrap_if_needed(conn)
    assert second["already"] is False
    assert second["bootstrapped"] == 1
    assert repo.summary(conn)["confirmed"] == 1
    conn.close()


def test_save_category_confirm_and_rule_suggestion() -> None:
    conn = _conn()
    with conn:
        conn.executemany(
            "INSERT INTO etfs (code, name, fund_type, status) VALUES (?, ?, ?, 'active')",
            [
                ("512480", "半导体ETF", "指数型-股票"),
                ("159999", "新发算力ETF", "指数型-股票"),
                ("518880", "黄金ETF", "指数型-其他"),
            ],
        )
    repo.bootstrap_if_needed(conn)
    rev_before = repo.category_revision(conn)
    repo.save_categories([{"code": "159999", "category": "industry_theme", "note": "人工确认"}], conn)
    assert repo.category_revision(conn) != rev_before
    rows = {row["code"]: row for row in repo.list_categories(conn=conn, state="all")["rows"]}
    assert rows["159999"]["category"] == "industry_theme"
    assert rows["159999"]["source"] == "manual"
    assert rows["159999"]["note"] == "人工确认"
    assert repo.summary(conn)["unmarked"] == 0
    assert repo.industry_theme_codes(conn) == ["159999", "512480"]

    # 新增规则只改变建议，不自动改写已确认标签
    rule = repo.save_rule(
        {
            "priority": 5,
            "field": "name",
            "match_type": "contains",
            "pattern": "黄金",
            "category": "other",
            "enabled": True,
            "note": "商品",
        },
        conn,
    )
    rows = {row["code"]: row for row in repo.list_categories(conn=conn, state="all")["rows"]}
    assert rows["518880"]["suggested_category"] == "other"
    assert rows["518880"]["suggested_rule_id"] == rule["id"]
    repo.delete_rule(rule["id"], conn)
    assert all(item["id"] != rule["id"] for item in repo.load_rules(conn))

    filtered = repo.list_categories(conn=conn, state="all", category="industry_theme")
    assert {row["code"] for row in filtered["rows"]} == {"512480", "159999"}
    queried = repo.list_categories(conn=conn, state="all", q="算力")
    assert [row["code"] for row in queried["rows"]] == ["159999"]

    first_page = repo.list_categories(conn=conn, state="all", page=1, page_size=2)
    second_page = repo.list_categories(conn=conn, state="all", page=2, page_size=2)
    assert first_page["total"] == 3
    assert second_page["total"] == 3
    assert first_page["page"] == 1 and second_page["page"] == 2
    assert first_page["page_size"] == 2
    assert len(first_page["rows"]) == 2
    assert [row["code"] for row in first_page["rows"] + second_page["rows"]] == [
        "159999",
        "512480",
        "518880",
    ]
    conn.close()


def test_default_rules_are_db_managed_and_overridable() -> None:
    conn = _conn()
    rules = repo.load_rules(conn)
    assert len(rules) == len(default_rules())
    rule = next(item for item in rules if item["field"] == "fund_type" and item["pattern"] == "指数型-股票")
    repo.save_rule({**rule, "enabled": False}, conn)
    with conn:
        conn.execute(
            "INSERT INTO etfs (code, name, fund_type, status) VALUES "
            "('512480', '半导体ETF', '指数型-股票', 'active')"
        )
    repo.bootstrap_if_needed(conn)
    assert repo.summary(conn)["category_counts"]["industry_theme"] == 0
    assert repo.summary(conn)["category_counts"]["other"] == 1
    conn.close()
