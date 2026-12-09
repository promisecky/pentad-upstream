"""数据架构 spec 的覆盖率：表、API、页面、链路不能互相漂移。"""

from __future__ import annotations

from domains.facts import store as analytics_repo
from domains.scoring.core import store as core_store
from domains.shared.db import get_conn
from domains.strategy import store as strategy_store
from pages.architecture import spec as architecture
from pages.strategy.today.screen import store as screen_store


def _actual_tables() -> set[str]:
    conn = get_conn()
    analytics_repo.ensure_schema(conn)
    strategy_store.ensure_schema(conn)
    core_store.ensure_schema(conn)
    screen_store.ensure_schema(conn)
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    return {str(row[0]) for row in rows if not str(row[0]).startswith("sqlite_")}


def test_tables_cover_sqlite_schema() -> None:
    spec = {table["name"] for table in architecture.TABLES}
    optional = {table["name"] for table in architecture.TABLES if table.get("optional")}
    actual = _actual_tables()
    assert actual <= spec
    assert spec - optional == actual


def test_pipeline_and_api_table_references_exist() -> None:
    known = {table["name"] for table in architecture.TABLES}

    def names(values: list[str]) -> set[str]:
        out: set[str] = set()
        for value in values:
            if value.endswith("*"):
                assert any(item.startswith(value[:-1]) for item in known), value
                out.update(item for item in known if item.startswith(value[:-1]))
            else:
                assert value in known, value
                out.add(value)
        return out

    for pipeline in architecture.PIPELINES:
        for step in pipeline["steps"]:
            names(step["reads"])
            names(step["writes"])
    for api in architecture.APIS:
        names(api["reads"])
        names(api["writes"])


def test_pages_reference_existing_apis_and_every_page_has_route() -> None:
    api_ids = {api["id"] for api in architecture.APIS}
    for page in architecture.PAGES:
        assert page["route"].startswith("/")
        for api_id in page["apis"]:
            assert api_id in api_ids, (page["route"], api_id)
    routes = {page["route"] for page in architecture.PAGES}
    assert {
        "/",
        "/macro",
        "/strategy/today",
        "/strategy/trades",
        "/strategy/backtest",
        "/etfs",
        "/etf/:code",
        "/factors",
        "/lessons",
        "/jobs",
        "/schedules",
        "/architecture",
    } <= routes


def test_table_roles_and_duplicate_refs_are_valid() -> None:
    known = {table["name"] for table in architecture.TABLES}
    roles = {"raw", "fact", "read_model", "legacy"}
    assert set(architecture.TABLE_META) == known
    for table in architecture.TABLES:
        meta = architecture.TABLE_META[table["name"]]
        assert meta["role"] in roles, table["name"]
        if "canonical" in meta:
            assert meta["canonical"] in known, (table["name"], meta["canonical"])
        for overlap in meta.get("overlaps", []):
            assert overlap in known, (table["name"], overlap)
        if "replacement" in meta:
            assert meta["replacement"] in known, (table["name"], meta["replacement"])


def test_read_models_are_rebuildable_and_legacy_has_replacement() -> None:
    data = architecture.payload()
    for table in data["tables"]:
        if table["role"] == "read_model":
            assert table["producers"], f"{table['name']} 读模型必须可从链路重建"
        if table["role"] == "legacy":
            assert table.get("replacement"), f"{table['name']} legacy 必须有替代表"


def test_payload_builds_reverse_lineage() -> None:
    data = architecture.payload()
    assert data["counts"]["tables"] == len(architecture.TABLES)
    assert data["counts"]["pages"] == len(architecture.PAGES)

    tables = {table["name"]: table for table in data["tables"]}
    today = next(page for page in data["pages"] if page["route"] == "/strategy/today")
    assert "GET /api/strategies/overview" in today["apis"]
    assert "strategy_position_daily" in today["tables"]
    assert "/strategy/today" in tables["strategy_position_daily"]["pages"]
    assert tables["strategy_position_daily"]["producers"], "账本表必须有生产者"

    # 多页面共享同一张表时，反向索引应列出全部页面。
    shared = tables["fact_macro_daily"]["pages"]
    assert "/macro" in shared and "/strategy/today" in shared
