"""ETF 明细读模型门面：清单/K线/份额/分类清单/Agent 元数据的只读聚合。

分层位置：本模块属于 marketdata 内部，只为 `marketdata/api.py::EtfCatalogReader`
提供实现；上层不得直接 import 本文件，一律经 api 工厂获取。所有方法严格只读
（元数据读取前的 `ensure_metadata_schema` 为幂等建表防御，不改业务数据），
不联网、不写业务表；全部委托既有 repository 函数，不复制查询逻辑。
"""

from __future__ import annotations

import sqlite3
from typing import Any

from app.core.db import get_conn
from app.finance.marketdata.categories import INDUSTRY_THEME
from app.finance.marketdata.repositories import categories as category_repo
from app.finance.marketdata.repositories import daily as daily_repo
from app.finance.marketdata.repositories import etfs as etf_repo
from app.finance.marketdata.repositories import exposures as exposure_repo
from app.finance.marketdata.repositories import metadata as metadata_repo
from app.finance.marketdata.repositories import shares as shares_repo


def _conn(conn: sqlite3.Connection | None) -> sqlite3.Connection:
    return conn or get_conn()


class EtfCatalogService:
    """实现 `EtfCatalogReader`；进程内单例，全部方法只读。"""

    # ---- 清单与覆盖 ----

    def list_with_coverage(self) -> list[dict[str, Any]]:
        """全量 ETF 清单 + 每只的 K线/份额覆盖状态；委托 `etfs.list_with_coverage`。"""
        return etf_repo.list_with_coverage()

    def list_coverage_page(
        self,
        status: str = "all",
        q: str | None = None,
        page: int = 1,
        page_size: int = 50,
        sort_by: str = "code",
        sort_order: str = "asc",
    ) -> dict[str, Any]:
        """ETF 原始数据分页读模型（后端筛选/排序/分页 + 全局统计）。

        参数透传 `etfs.list_coverage_page`；非法筛选值抛 ValueError，由调用方
        （router）折算为 400。只读。
        """
        return etf_repo.list_coverage_page(
            status=status,
            q=q,
            page=page,
            page_size=page_size,
            sort_by=sort_by,
            sort_order=sort_order,
        )

    # ---- 日线 / 份额明细 ----

    def daily_history(self, code: str, limit: int = 800) -> list[dict[str, Any]]:
        """某 ETF 最近 `limit` 条日线（qfq close + raw_close）；只读 `etf_daily`。"""
        return daily_repo.history(code, limit)

    def shares_history(self, code: str, limit: int = 2000) -> list[dict[str, Any]]:
        """某 ETF 最近 `limit` 条份额；只读 `etf_shares`。"""
        return shares_repo.history(code, limit)

    def share_scale_events(self, code: str) -> list[dict[str, Any]]:
        """某 ETF 的份额折算/拆分甄别事件（date/method/ratio）；只读 `etf_share_scale`。"""
        return shares_repo.scale_events(code)

    # ---- 分类清单 / 暴露 ----

    def list_categories(
        self,
        category: str | None = None,
        industry: str | None = None,
        board: str | None = None,
        q: str | None = None,
        unclassified: bool = False,
        page: int = 1,
        page_size: int = 50,
    ) -> dict[str, Any]:
        """ETF 分类清单分页读模型（汇总 + 元数据 + 当前页）；非法参数抛 ValueError；只读。"""
        return category_repo.list_categories(
            category=category,
            industry=industry,
            board=board,
            q=q,
            unclassified=unclassified,
            page=page,
            page_size=page_size,
        )

    def list_industry_exposures(
        self,
        q: str | None = None,
        industry: str | None = None,
        multi_only: bool = False,
        page: int = 1,
        page_size: int = 50,
    ) -> dict[str, Any]:
        """行业主题 ETF 多行业暴露分页读模型；只读。"""
        return exposure_repo.list_industry_exposures(
            q=q, industry=industry, multi_only=multi_only, page=page, page_size=page_size
        )

    def classification_summary(self, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
        """分类分布汇总（category/industry/board 计数）；只读 `etf_category`。"""
        return category_repo.summary(_conn(conn))

    def exposure_summary(self, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
        """暴露覆盖汇总（total/exposure_rows/multi/single）；只读 `etf_industry_exposure`。"""
        return exposure_repo.exposure_summary(_conn(conn))

    def static_category_rows(self) -> list[Any]:
        """代码库静态分类种子行（仅用于数量核对；不读库、不覆盖 DB）。"""
        return list(category_repo.load_static_categories())

    def category_revision(self, conn: sqlite3.Connection | None = None) -> str:
        """当前分类版本标记；只读。"""
        return category_repo.category_revision(_conn(conn))

    def pending_change_count(self, conn: sqlite3.Connection | None = None) -> int:
        """尚未被派生修复消费的历史变化条数；只读 `etf_data_change`。"""
        row = _conn(conn).execute(
            "SELECT COUNT(*) FROM etf_data_change WHERE status='pending'"
        ).fetchone()
        return int(row[0] or 0)

    def broad_board_counts(self, conn: sqlite3.Connection | None = None) -> tuple[dict[str, int], int]:
        """宽基板块归属统计：返回 `({board: 只数}, 大宽基只数)`；只读 `etf_category`。"""
        counts: dict[str, int] = {}
        large = 0
        for row in _conn(conn).execute(
            "SELECT board, COUNT(*) FROM etf_category WHERE category='broad' GROUP BY board"
        ):
            board = str(row[0]) if row[0] not in (None, "") else None
            if board is None:
                large += int(row[1] or 0)
            else:
                counts[board] = int(row[1] or 0)
        return counts, large

    # ---- 自动分类 / Agent 元数据读取 ----

    def unclassified_active_rows(
        self, conn: sqlite3.Connection | None = None
    ) -> list[dict[str, Any]]:
        """在册且尚无有效分类的 ETF 行（code/name/fund_type/list_date/track_index）；只读。"""
        return category_repo.list_unclassified_active(_conn(conn))

    def is_unclassified_active(self, code: str, conn: sqlite3.Connection | None = None) -> bool:
        """该代码是否仍为“在册且未分类”（自动分类应用前置校验）；只读。"""
        row = _conn(conn).execute(
            "SELECT 1 FROM etfs e LEFT JOIN etf_category c ON c.code=e.code "
            "WHERE e.code=? AND e.status='active' AND c.code IS NULL",
            (code,),
        ).fetchone()
        return row is not None

    def category_of(self, code: str, conn: sqlite3.Connection | None = None) -> str | None:
        """某 ETF 当前分类（未分类返回 None）；只读。"""
        row = _conn(conn).execute(
            "SELECT category FROM etf_category WHERE code=?", (code,)
        ).fetchone()
        return str(row[0]) if row is not None and row[0] is not None else None

    def industry_theme_category(self) -> str:
        """行业主题分类常量（`INDUSTRY_THEME`），避免上层 import 内部模块取常量。"""
        return INDUSTRY_THEME

    def metadata_snapshot(self, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
        """分类/行业/板块元数据快照（含 allow 开关与板块关联行业）；只读、幂等建表。

        返回 `{categories:[to_dict...], industries:[to_dict...], boards:[dict...]}`，
        与 Agent 提示词的元数据快照形状一致。
        """
        connection = _conn(conn)
        metadata_repo.ensure_metadata_schema(connection)
        return {
            "categories": [item.to_dict() for item in metadata_repo.list_categories(connection)],
            "industries": [item.to_dict() for item in metadata_repo.list_industries(connection)],
            "boards": metadata_repo.board_definitions(connection),
        }

    def metadata_labels(self, conn: sqlite3.Connection | None = None) -> dict[str, dict[str, str]]:
        """三类元数据的 value→label 映射 `{category|industry|board: {...}}`；只读。"""
        connection = _conn(conn)
        metadata_repo.ensure_metadata_schema(connection)
        return {
            "industry": {item.value: item.label for item in metadata_repo.list_industries(connection)},
            "category": {item.value: item.label for item in metadata_repo.list_categories(connection)},
            "board": {item.value: item.label for item in metadata_repo.list_boards(connection)},
        }

    def classification_rows(self, conn: sqlite3.Connection | None = None) -> list[dict[str, Any]]:
        """全部 ETF × 分类关联的扁平行（code/name/fund_type/list_date/track_index/
        status/category/industry/board，按 code 升序）；供 Agent 范围快照在应用层过滤；只读。"""
        rows = _conn(conn).execute(
            "SELECT e.code, e.name, e.fund_type, e.list_date, e.track_index, e.status, "
            "c.category, c.industry, c.board "
            "FROM etfs e LEFT JOIN etf_category c ON c.code=e.code ORDER BY e.code"
        ).fetchall()
        return [dict(row) for row in rows]

    def industry_exposure_map(self, conn: sqlite3.Connection | None = None) -> dict[str, dict[str, float]]:
        """code -> {industry: weight} 全量暴露映射；只读 `etf_industry_exposure`。"""
        out: dict[str, dict[str, float]] = {}
        for row in _conn(conn).execute("SELECT code, industry, weight FROM etf_industry_exposure"):
            out.setdefault(str(row[0]), {})[str(row[1])] = float(row[2])
        return out
