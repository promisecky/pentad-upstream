"""L1 原始行情模块对外接口（marketdata 子包边界）。

分层位置：本文件是 marketdata 的唯一对外边界；上层（application / api / scheduler）
只依赖这里的 Protocol 与工厂函数，不得 import `marketdata.*` 内部实现。
具体实现由 `marketdata/service.py::MarketDataService` 提供，内部再分派到
`jobs.py`（抓取/落库）、`repositories/*`（读写表）与 `sources/*`（外部行情源）。

读写拆分（Backend code style SOP §5 写入路径唯一的类型化表达）：
- `MarketDataReader`：只读查询与不落库的实时计算（如实时行情 `quotes`，联网抓取但
  不写任何表，语义等同只读）；
- `MarketDataWriter`：写库/联网刷新/回填/分类元数据落库与修复标记，是 L1 表的唯一
  写入口集合；
- 不提供读写合并别名：上层必须按用途声明 Reader 或 Writer，边界即文档。

页面级只读聚合（新增边界，全部只读、不落库）：
- `EtfCatalogReader`：清单/覆盖分页、日线与份额明细、分类清单与暴露列表、元数据快照、
  自动分类目标筛选——数据字典 ETF 页 / 分类页 / Agent 的唯一读取入口，实现
  `catalog.py::EtfCatalogService`（薄委托 repositories）；
- `EtfFlowsReader` / `EtfFlowsWriter`：`etf_flow_daily` 份额流量页读模型与唯一写入口，
  实现 `flows.py::EtfFlowsService`。

纯函数与常量 re-export（上层与测试不得再 import `marketdata.kline` / `categories` 内部）：
`KLINE_PERIODS` / `resample_bars` / `attach_macd` / `latest_macd_state` / `INDUSTRY_THEME`。
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Protocol

from app.finance.marketdata.categories import BOARD_LINKED_INDUSTRIES, INDUSTRY_THEME
from app.finance.marketdata.kline import aggregate as _kline_aggregate
from app.finance.marketdata.kline import macd as _kline_macd
from app.finance.marketdata.kline import states as _kline_states
from app.finance.marketdata.universe import (  # noqa: F401 — 共享股票池谓词的对外 re-export
    EQUITY_FUND_TYPE,
    NON_EQUITY_CATEGORIES,
    is_equity_etf,
    load_etf_meta,
)

KLINE_PERIODS: tuple[str, ...] = tuple(_kline_aggregate.PERIODS)
INDUSTRY_THEME = INDUSTRY_THEME
BOARD_LINKED_INDUSTRIES = BOARD_LINKED_INDUSTRIES


def resample_bars(rows: Sequence[dict[str, Any]], period: str) -> list[dict[str, Any]]:
    """K 线重采样（day/week/month 见 `KLINE_PERIODS`）；纯计算，不读库。"""
    return _kline_aggregate.resample(list(rows), period)


def attach_macd(bars: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """给 K 线序列附 MACD DIF/DEA/柱；纯计算，全历史预热口径。"""
    return _kline_macd.attach(list(bars))


def latest_macd_state(bars: Sequence[dict[str, Any]], period: str) -> dict[str, Any] | None:
    """取序列末端的 MACD 收敛/扩散与水上水下状态；空序列返回 None；纯计算。"""
    return _kline_states.latest(list(bars), period)


class MarketDataReader(Protocol):
    """L1 只读查询接口：不写任何表；`quotes` 允许联网但不落库。"""

    def active_codes(self) -> list[str]:
        """当前在册（status=active）ETF 代码列表；只读 `etfs` 表。"""
        ...

    def all_codes(self) -> list[str]:
        """全部已收录 ETF 代码（含退市）；只读 `etfs` 表。"""
        ...

    def missing_codes(self, day: str) -> list[str]:
        """`day` 尚无日线记录的在册代码；只读 `etf_daily`/`etfs`，供写入方选批。"""
        ...

    def final_bar_ready(self, now: Any = None) -> bool:
        """目标日 16:15 终值行情是否就绪（纯时间判断，不查库不联网）。"""
        ...

    def daily_latest(self) -> str | None:
        """`etf_daily` 已入库的最新日期；空表返回 None；只读。"""
        ...

    def quotes(
        self, codes: Sequence[str], timeout: float | None = None
    ) -> dict[str, dict[str, Any]]:
        """批量实时行情（联网但不落库）：code -> 行情字段；抓取失败返回空 dict。"""
        ...

    def is_trading_time(self, now: Any = None) -> bool:
        """当前（或给定时刻）是否处于 A 股连续竞价时段；纯时间判断。"""
        ...

    def qfq_revision(self) -> str:
        """前复权数据版本标记（复权事件表聚合哈希）；无记录返回空串；只读。"""
        ...

    def share_scale_revision(self) -> str:
        """份额折算甄别版本标记；只读 `etf_share_scale`/水位。"""
        ...

    def data_self_check(self, limit: int = 10, include_theme_growth: bool = True) -> dict[str, Any]:
        """只读运行 ETF 原始数据与派生口径自检，返回结构化报告 dict。"""
        ...

    def pending_data_changes(self) -> list[dict[str, Any]]:
        """尚未被派生修复消费的 `etf_data_change` 待修复记录列表；只读。"""
        ...

    def data_repair_plan(self) -> dict[str, Any]:
        """运行自检并给出派生修复建议 `{required, start, reasons, report...}`；只读。"""
        ...

    def data_quality_report(self, limit: int = 10, include_theme_growth: bool = True) -> dict[str, Any]:
        """自检报告 + 建议修复计划的运维形状 `{**report, repair_plan}`；只读，供 Ops 页。"""
        ...


class MarketDataWriter(Protocol):
    """L1 写入接口：写原始表/分类表/修复标记，全部伴随联网抓取或本地重算。"""

    def refresh_universe(self) -> dict[str, Any]:
        """刷新在册 ETF 清单并标记长期缺席标的退市；写 `etfs`，返回新增/更新统计。"""
        ...

    def ensure_daily(self, day: str, codes: Sequence[str] | None = None) -> dict[str, Any]:
        """确保 `day` 的 ETF 日线终值落库。

        盘后终值就绪或次日盘前/非交易日补上一交易日时走批量行情快路径，仅对除权
        标的补拉 qfq 重叠 K 线；其余回退逐只 K 线。只写 `etf_daily`（及复权事件/
        变化日志），不触碰派生表。被限流时返回含 `blocked` 的结果，不抛异常。
        """
        ...

    def backfill_daily_full(self) -> dict[str, Any]:
        """全历史回填 ETF 日线（联网 + 写 `etf_daily`）；返回逐代码统计。"""
        ...

    def backfill_daily_incremental(self, cutoff: str) -> dict[str, Any]:
        """种子恢复后的增量回填：只补 `cutoff` 之后与从未有 K 线的标的；无缺口时跳过。"""
        ...

    def ensure_index(self, day: str) -> dict[str, Any]:
        """确保指数日线最新；写 `index_daily`（联网拉 CSIndex）。"""
        ...

    def backfill_index(self) -> dict[str, Any]:
        """指数全历史回填；写 `index_daily`。"""
        ...

    def ensure_shares(self, day: str, recent_days: int = 4) -> dict[str, Any]:
        """补全截至 `day` 的 ETF 份额（联网 akshare，写 `etf_shares`）。"""
        ...

    def backfill_shares_range(self, end: str, recent_days: int = 0) -> dict[str, Any]:
        """区间份额回填（写 `etf_shares`）；`recent_days=0` 表示从最早缺失日补齐。"""
        ...

    def detect_share_conversions(self, since: str | None = None) -> dict[str, Any]:
        """甄别份额折算/拆分事件；写 `etf_share_scale` 与变化日志，返回事件统计。"""
        ...

    def audit_adjustments(self) -> dict[str, Any]:
        """复权审计：比对现价 prev_close 与库存前收，补记除权/拆分事件；写复权事件表。"""
        ...

    def sync_static_etf_categories(self) -> dict[str, Any]:
        """为缺失分类/暴露的 ETF 播种代码库默认值；不覆盖已有编辑；有补入时递增分类版本。"""
        ...

    def save_category_association(
        self, payload: dict[str, Any], conn: sqlite3.Connection | None = None
    ) -> dict[str, Any]:
        """新增/修改单只 ETF 的分类、主行业、板块与暴露；变更有派生修复日志；非法输入抛 ValueError。

        `conn` 缺省用全局连接；Agent 编排注入专用连接时透传给同一 repository 写入口，
        不产生第二条写入路径。
        """
        ...

    def delete_category_association(self, code: str) -> dict[str, Any]:
        """移除单只 ETF 的分类与暴露关联；成功递增分类版本并写修复日志；不存在抛 ValueError。"""
        ...

    def save_industry_exposures(
        self, code: str, items: list[dict[str, Any]], conn: sqlite3.Connection | None = None
    ) -> dict[str, Any]:
        """整体替换行业主题 ETF 的多行业暴露（合计 100%，主行业最大）；违反约束抛 ValueError。

        `conn` 语义同 `save_category_association`：仅透传到同一写入口。
        """
        ...

    def create_category_option(self, kind: str, payload: dict[str, Any]) -> dict[str, Any]:
        """新增分类/行业/板块下拉元数据选项（只写元数据表）；非法或重复抛 ValueError。"""
        ...

    def update_category_option(
        self, kind: str, value: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        """修改下拉选项标签/描述/排序/分类开关；value 不可改名；不存在抛 ValueError。"""
        ...

    def delete_category_option(self, kind: str, value: str) -> dict[str, Any]:
        """删除未被引用的下拉选项；仍被引用时抛 ValueError。"""
        ...

    def set_board_industries(
        self, board: str, industries: list[str], conn: sqlite3.Connection | None = None
    ) -> dict[str, Any]:
        """替换板块关联行业；有变化时递增分类版本并写派生修复日志；`conn` 同上仅透传。"""
        ...

    def mark_data_changes_repaired(self, ids: list[int], repaired_until: str) -> int:
        """把已重算完成的待修复历史变化标记为 repaired；返回标记条数。"""
        ...

    def sync_derived_revisions(self, repaired_until: str) -> dict[str, Any]:
        """记录派生数据已同步到当前 qfq/份额/分类版本；写派生版本标记。"""
        ...


# 进程内单例：Reader/Writer 共用同一个 MarketDataService 实例，
# 保证 L1 写入路径唯一（SOP §5）。首次调用才导入实现，避免模块初始化耦合。
if TYPE_CHECKING:
    from app.finance.marketdata.service import MarketDataService

_SERVICE: MarketDataService | None = None


def _service() -> MarketDataService:
    global _SERVICE
    if _SERVICE is None:
        from app.finance.marketdata.service import MarketDataService

        _SERVICE = MarketDataService()
    return _SERVICE


def get_market_reader() -> MarketDataReader:
    """返回 L1 只读接口（进程内单例）；读模型/查询用例使用。"""
    return _service()


def get_market_writer() -> MarketDataWriter:
    """返回 L1 写入接口（与 Reader 同一单例）；仅写入用例（经 TaskRunner）使用。"""
    return _service()


class EtfCatalogReader(Protocol):
    """ETF 页面级只读聚合接口：清单/覆盖、日线与份额明细、分类清单、元数据快照。

    实现落点 `catalog.py::EtfCatalogService`（薄委托 repositories，严格只读）。
    数据字典 ETF 页 / 分类页 / Agent 编排 / 自动分类任务只依赖本接口；
    分类与暴露的写入一律走 `MarketDataWriter`。
    """

    def list_with_coverage(self) -> list[dict[str, Any]]:
        """全量 ETF 清单 + 每只 K线/份额覆盖状态；只读 `etfs/etf_daily/etf_shares`。"""
        ...

    def list_coverage_page(
        self,
        status: str = "all",
        q: str | None = None,
        page: int = 1,
        page_size: int = 50,
        sort_by: str = "code",
        sort_order: str = "asc",
    ) -> dict[str, Any]:
        """ETF 原始数据分页读模型（搜索/筛选/排序/分页 + 全局统计）。

        非法筛选值抛 ValueError（由 router 折算 400）；只读。
        """
        ...

    def daily_history(self, code: str, limit: int = 800) -> list[dict[str, Any]]:
        """某 ETF 最近 `limit` 条日线（qfq close + raw_close）；只读 `etf_daily`。"""
        ...

    def shares_history(self, code: str, limit: int = 2000) -> list[dict[str, Any]]:
        """某 ETF 最近 `limit` 条份额；只读 `etf_shares`。"""
        ...

    def share_scale_events(self, code: str) -> list[dict[str, Any]]:
        """某 ETF 份额折算/拆分甄别事件（date/method/ratio）；只读 `etf_share_scale`。"""
        ...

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
        """ETF 分类清单分页读模型（汇总+元数据+当前页）；非法参数抛 ValueError；只读。"""
        ...

    def list_industry_exposures(
        self,
        q: str | None = None,
        industry: str | None = None,
        multi_only: bool = False,
        page: int = 1,
        page_size: int = 50,
    ) -> dict[str, Any]:
        """行业主题 ETF 多行业暴露分页读模型；只读。"""
        ...

    def classification_summary(self, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
        """分类分布汇总（category/industry/board 计数）；只读，`conn` 缺省用全局连接。"""
        ...

    def exposure_summary(self, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
        """暴露覆盖汇总（total/exposure_rows/multi/single）；只读。"""
        ...

    def static_category_rows(self) -> list[Any]:
        """代码库静态分类种子行（仅数量核对；不读库、不覆盖 DB）。"""
        ...

    def category_revision(self, conn: sqlite3.Connection | None = None) -> str:
        """当前分类版本标记；只读。"""
        ...

    def pending_change_count(self, conn: sqlite3.Connection | None = None) -> int:
        """待派生修复的 `etf_data_change` 条数；只读。"""
        ...

    def broad_board_counts(
        self, conn: sqlite3.Connection | None = None
    ) -> tuple[dict[str, int], int]:
        """宽基板块归属统计 `({board: 只数}, 大宽基只数)`；只读 `etf_category`。"""
        ...

    def unclassified_active_rows(
        self, conn: sqlite3.Connection | None = None
    ) -> list[dict[str, Any]]:
        """在册且尚无有效分类的 ETF 行（自动分类任务目标集）；只读。"""
        ...

    def is_unclassified_active(self, code: str, conn: sqlite3.Connection | None = None) -> bool:
        """该代码是否仍为“在册且未分类”（自动分类应用前置校验）；只读。"""
        ...

    def category_of(self, code: str, conn: sqlite3.Connection | None = None) -> str | None:
        """某 ETF 当前分类（未分类返回 None）；只读。"""
        ...

    def industry_theme_category(self) -> str:
        """行业主题分类常量；等价于模块级 `INDUSTRY_THEME` re-export。"""
        ...

    def metadata_snapshot(self, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
        """分类/行业/板块元数据快照（含 allow 开关与板块关联行业）；只读、幂等建表。"""
        ...

    def metadata_labels(self, conn: sqlite3.Connection | None = None) -> dict[str, dict[str, str]]:
        """三类元数据 value→label 映射 `{category|industry|board: {...}}`；只读。"""
        ...

    def classification_rows(self, conn: sqlite3.Connection | None = None) -> list[dict[str, Any]]:
        """全部 ETF × 分类关联扁平行（code 升序，含 status）；供 Agent 范围快照过滤；只读。"""
        ...

    def industry_exposure_map(
        self, conn: sqlite3.Connection | None = None
    ) -> dict[str, dict[str, float]]:
        """code -> {industry: weight} 全量暴露映射；只读。"""
        ...


class EtfFlowsReader(Protocol):
    """`etf_flow_daily` 份额流量只读接口（/flows 页与指数合并成本/筹码）。

    实现落点 `flows.py::EtfFlowsService`；宽基单口径（计算时已过滤 category）。
    """

    def meta(self, conn: sqlite3.Connection) -> dict[str, Any]:
        """流量表覆盖元信息（首/末日期、行数）；只读。"""
        ...

    def daily_series(self, conn: sqlite3.Connection, start: str, end: str) -> list[dict[str, Any]]:
        """区间每日全市场净申赎序列；只读。"""
        ...

    def day_detail(self, conn: sqlite3.Connection, day: str, limit: int = 8) -> dict[str, Any]:
        """单日 Top 增/减宽基明细；只读。"""
        ...

    def range_stats(
        self, conn: sqlite3.Connection, start: str, end: str, top_n: int = 20
    ) -> dict[str, Any]:
        """区间累计、单基金 TOP 增/减、金额最大单日；只读。"""
        ...

    def cost_and_chips(
        self, conn: sqlite3.Connection, code: str, start: str, end: str
    ) -> dict[str, Any]:
        """单只宽基移动加权成本线 + 筹码分布；只读。"""
        ...

    def index_buckets(self, conn: sqlite3.Connection, start: str, end: str) -> list[dict[str, Any]]:
        """区间内跟踪指数分桶（哪些指数有流量数据）；只读。"""
        ...

    def cost_and_chips_by_index(
        self, conn: sqlite3.Connection, label: str, start: str, end: str
    ) -> dict[str, Any]:
        """指数合并移动加权成本线 + 筹码分布（以指数点位表达）；只读。"""
        ...

    def flow_overview(self, conn: sqlite3.Connection, start: str, end: str) -> dict[str, Any]:
        """区间流量总览（国家队动向汇总口径）；只读。"""
        ...


class EtfFlowsWriter(Protocol):
    """`etf_flow_daily` 唯一写接口；只应经 `RefreshEtfFlows` 用例由 TaskRunner 串行触发。"""

    def refresh(
        self,
        conn: sqlite3.Connection,
        full: bool = False,
        end: str | None = None,
        report: Any = None,
    ) -> dict[str, Any]:
        """重算宽基日度净申赎物化表：full=先清表全量重建，否则从已存最大日增量。

        返回 `{"mode", "from", "rows"}` 回执；sqlite3.Error 直接抛出由 TaskRunner 记录。
        """
        ...


_CATALOG: EtfCatalogReader | None = None
_FLOWS: EtfFlowsReader | None = None


def get_etf_catalog_reader() -> EtfCatalogReader:
    """返回 ETF 页面级只读接口（进程内单例）；分类写路径见 `MarketDataWriter`。"""
    global _CATALOG
    if _CATALOG is None:
        from app.finance.marketdata.catalog import EtfCatalogService

        _CATALOG = EtfCatalogService()
    return _CATALOG


def get_etf_flows_reader() -> EtfFlowsReader:
    """返回份额流量只读接口（进程内单例）；/flows 页读模型使用。"""
    global _FLOWS
    if _FLOWS is None:
        from app.finance.marketdata.flows import EtfFlowsService

        _FLOWS = EtfFlowsService()
    return _FLOWS


def get_etf_flows_writer() -> EtfFlowsWriter:
    """返回份额流量写接口（与 Reader 同一单例）；仅 `RefreshEtfFlows` 用例使用。"""
    return get_etf_flows_reader()  # type: ignore[return-value]
