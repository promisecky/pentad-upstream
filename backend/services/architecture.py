"""数据架构的 canonical spec：表、API、页面、定时器与数据血缘。

这个文件是「数据架构」页面的唯一事实源。新增表/页面/API/链步骤时，
在下面补一条；`tests/test_architecture.py` 会校验：
- SQLite 里实际存在的表都在 TABLES 中；
- APIS/PIPELINES 引用的表名都真实存在；
- PAGES 引用的 API id 都存在；
- 每张表至少有一个生产者或明确的 remote/manual 来源。
"""

from __future__ import annotations

from typing import Any

LAYERS: list[dict[str, Any]] = [
    {"id": "source", "label": "外部来源", "description": "交易所 / 中证 / AkShare / 手工政策窗口"},
    {"id": "L1", "label": "L1 原始层", "description": "只落原始行情/份额/日历，不计算信号"},
    {"id": "L2", "label": "L2 派生层", "description": "按 signal_date 计算的宏观、核心/防御因子"},
    {"id": "L3", "label": "L3 策略与账本", "description": "节点决策、日度账本、周/月物化"},
    {"id": "page", "label": "API / 页面", "description": "只读 API 与前端路由"},
]

# kind: remote / seed / computed / cache / manual
TABLES: list[dict[str, Any]] = [
    {"name": "etfs", "layer": "L1", "kind": "remote", "origin": "AkShare 基金名录 + seed 快照",
     "description": "ETF 名录、fund_type、上市日与跟踪指数"},
    {"name": "etf_daily", "layer": "L1", "kind": "remote", "origin": "腾讯/新浪日K + seed 快照",
     "description": "ETF 日K（开高低收/量）；16:15 后覆盖为收盘终值"},
    {"name": "etf_shares", "layer": "L1", "kind": "remote", "origin": "交易所份额（T+1）+ seed 快照",
     "description": "ETF 每日份额（亿份）"},
    {"name": "etf_share_scale", "layer": "L1", "kind": "computed", "origin": "etf_daily + etf_shares 折算甄别",
     "description": "份额跳变是折算还是真实申赎；避免把折算当资金流"},
    {"name": "trade_calendar", "layer": "L1", "kind": "remote", "origin": "AkShare 交易日历 + seed 快照",
     "description": "A 股交易日序列"},
    {"name": "indices", "layer": "L1", "kind": "remote", "origin": "中证/交易所指数名录",
     "description": "指数代码与名称"},
    {"name": "index_daily", "layer": "L1", "kind": "remote", "origin": "中证/交易所指数日线 + seed 快照",
     "description": "指数日线；沪深300 用于 MA250 风险门控"},
    {"name": "calendar_events", "layer": "L1", "kind": "remote", "origin": "AkShare/Baidu + 手工政策窗口 YAML",
     "description": "中国宏观数据/政策会议；tentative 窗口不伪造精确日期"},
    {"name": "calendar_meta", "layer": "L1", "kind": "computed", "origin": "calendar_sync 元信息",
     "description": "上次同步时间、覆盖范围、失败状态"},

    {"name": "fact_macro_daily", "layer": "L2", "kind": "computed", "origin": "etf_daily + index_daily",
     "description": "沪深300/MA250、breadth60、risk_condition；三策略共享"},
    {"name": "fact_macro_breadth", "layer": "L2", "kind": "computed", "origin": "etf_daily + fact_macro_daily",
     "description": "MA60 水位快照，宏观页直接读，避免每次重算全历史"},
    {"name": "fact_macro_intraday", "layer": "L2", "kind": "computed", "origin": "盘中行情采样",
     "description": "交易时段每 15 秒的广度/温度序列"},
    {"name": "factor_core_daily", "layer": "L2", "kind": "computed", "origin": "迁移对账基线（analytics_backfill）",
     "description": "核心因子/排名的 L2 迁移表；当前链路的权威结果仍在 fitted_*"},
    {"name": "factor_defense_daily", "layer": "L2", "kind": "computed", "origin": "defense.build_at + defense_live",
     "description": "防御候选的下跌捕获、beta、波动、MA60 状态与入选结果"},

    {"name": "fitted_core_summary", "layer": "L3", "kind": "computed", "origin": "core_backfill 节点网格",
     "description": "5 日节点摘要：排名池、防御排除依据、generated_at"},
    {"name": "fitted_core_pick", "layer": "L3", "kind": "computed", "origin": "core_backfill 节点评分",
     "description": "节点排名/持仓/买卖动作；T-1 份额与决策日收盘"},
    {"name": "fitted_core_override", "layer": "L3", "kind": "computed", "origin": "防御触发日强换",
     "description": "非节点触发日的 core 强换摘要（生产 WIP；旧库可能缺表）", "optional": True},
    {"name": "fitted_core_override_pick", "layer": "L3", "kind": "computed", "origin": "防御触发日强换",
     "description": "强换日的排名与持仓（生产 WIP；旧库可能缺表）", "optional": True},
    {"name": "fitted_daily_summary", "layer": "L3", "kind": "computed", "origin": "build.rebuild_daily",
     "description": "日度记录摘要：评分池、命中率、净值归因"},
    {"name": "fitted_daily_pick", "layer": "L3", "kind": "computed", "origin": "build.rebuild_daily",
     "description": "日度核心/防御排名快照"},
    {"name": "fitted_daily_screen", "layer": "L3", "kind": "cache", "origin": "screen.cache.warm",
     "description": "筛选漏斗/全量排名的落盘快照（压缩 JSON）"},

    {"name": "strategy_state", "layer": "L3", "kind": "computed", "origin": "strategy_sync / defense_live",
     "description": "节点级三策略状态（normal/cash/defense）"},
    {"name": "strategy_holding", "layer": "L3", "kind": "computed", "origin": "strategy_sync / defense_live",
     "description": "节点目标持仓与权重"},
    {"name": "strategy_trade", "layer": "L3", "kind": "computed", "origin": "strategy_sync / defense_live",
     "description": "节点动作（hold/buy/sell）"},
    {"name": "strategy_ranking", "layer": "L3", "kind": "computed", "origin": "strategy_backfill / defense_live",
     "description": "节点周排名与防御排名"},
    {"name": "strategy_event", "layer": "L3", "kind": "computed", "origin": "strategy_sync / defense_live",
     "description": "防御触发/恢复/年线切换事件"},
    {"name": "strategy_nav", "layer": "L3", "kind": "computed", "origin": "strategy_ledger / legacy",
     "description": "策略净值曲线；core/gated legacy，defense 由日度账本重建"},
    {"name": "strategy_state_daily", "layer": "L3", "kind": "computed", "origin": "strategy_ledger.rebuild",
     "description": "三策略每日有效状态"},
    {"name": "strategy_position_daily", "layer": "L3", "kind": "computed", "origin": "strategy_ledger.rebuild",
     "description": "每日收盘后的实际持仓/权重"},
    {"name": "strategy_trade_ledger", "layer": "L3", "kind": "computed", "origin": "strategy_ledger.rebuild",
     "description": "原子买卖；卖出和买入都在决策日收盘"},
    {"name": "strategy_ledger_period", "layer": "L3", "kind": "cache", "origin": "strategy_ledger.materialize",
     "description": "周/月汇总物化，含三策略 cell payload"},
    {"name": "strategy_ledger_period_meta", "layer": "L3", "kind": "cache", "origin": "strategy_ledger.materialize",
     "description": "物化签名，账本变化即失效"},
    {"name": "api_read_model", "layer": "L3", "kind": "cache", "origin": "API 读时回填",
     "description": "API 响应读模型缓存；账本重建后整体失效，可清空重建"},
    {"name": "app_meta", "layer": "L3", "kind": "computed", "origin": "计算层 revision 元信息",
     "description": "统一 data_revision 与同步状态；所有读模型共用；不是页面数据"},
]


# 角色: raw=远程/原始, fact=必须保留的事实层, read_model=可重建读模型/缓存,
# legacy=迁移遗留（有替代表，确认后可删）。canonical/overlaps/replacement 用于
# 标注重复关系，Phase 0 只做标注，不改变任何计算或读写。
TABLE_META: dict[str, dict[str, Any]] = {
    "etfs": {"role": "raw"},
    "etf_daily": {"role": "raw"},
    "etf_shares": {"role": "raw"},
    "etf_share_scale": {"role": "fact"},
    "trade_calendar": {"role": "raw"},
    "indices": {"role": "raw"},
    "index_daily": {"role": "raw"},
    "calendar_events": {"role": "raw"},
    "calendar_meta": {"role": "fact"},
    "fact_macro_daily": {"role": "fact"},
    "fact_macro_breadth": {"role": "read_model", "canonical": "fact_macro_daily",
                           "overlaps": ["fact_macro_daily", "etf_daily"]},
    "fact_macro_intraday": {"role": "fact"},
    "factor_core_daily": {"role": "legacy", "replacement": "fitted_daily_pick",
                          "overlaps": ["fitted_core_pick", "fitted_daily_pick"]},
    "factor_defense_daily": {"role": "fact"},
    "fitted_core_summary": {"role": "fact"},
    "fitted_core_pick": {"role": "fact"},
    "fitted_core_override": {"role": "fact", "overlaps": ["fitted_core_summary", "fitted_core_pick"],
                             "planned_merge": "core_decision"},
    "fitted_core_override_pick": {"role": "fact", "overlaps": ["fitted_core_summary", "fitted_core_pick"],
                                  "planned_merge": "core_decision"},
    "fitted_daily_summary": {"role": "fact"},
    "fitted_daily_pick": {"role": "fact"},
    "fitted_daily_screen": {"role": "read_model", "canonical": "fitted_daily_pick",
                            "overlaps": ["fitted_daily_pick", "factor_defense_daily"]},
    "strategy_state": {"role": "read_model", "canonical": "fitted_core_summary",
                       "overlaps": ["fitted_core_summary", "fitted_core_override", "strategy_state_daily"]},
    "strategy_holding": {"role": "read_model", "canonical": "fitted_core_pick",
                         "overlaps": ["fitted_core_pick", "fitted_core_override_pick",
                                      "strategy_position_daily"]},
    "strategy_trade": {"role": "read_model", "canonical": "fitted_core_pick",
                       "overlaps": ["fitted_core_pick", "strategy_trade_ledger"]},
    "strategy_ranking": {"role": "read_model", "canonical": "fitted_core_pick",
                         "overlaps": ["fitted_core_pick", "factor_defense_daily"]},
    "strategy_event": {"role": "fact", "overlaps": ["fitted_core_override", "fact_macro_daily"]},
    "strategy_nav": {"role": "read_model", "canonical": "strategy_position_daily",
                     "overlaps": ["strategy_position_daily", "strategy_trade_ledger"]},
    "strategy_state_daily": {"role": "fact"},
    "strategy_position_daily": {"role": "fact"},
    "strategy_trade_ledger": {"role": "fact"},
    "strategy_ledger_period": {"role": "read_model", "canonical": "strategy_position_daily",
                               "overlaps": ["strategy_position_daily", "strategy_trade_ledger"]},
    "strategy_ledger_period_meta": {"role": "read_model", "canonical": "strategy_ledger_period",
                                    "overlaps": ["strategy_ledger_period"]},
    "api_read_model": {"role": "read_model",
                       "overlaps": ["strategy_state_daily", "strategy_position_daily",
                                    "strategy_nav", "fitted_core_pick"]},
    "app_meta": {"role": "fact"},
}


def _step(
    name: str,
    reads: list[str],
    writes: list[str],
    algorithm: str,
    note: str = "",
) -> dict[str, Any]:
    return {"name": name, "reads": reads, "writes": writes, "algorithm": algorithm, "note": note}


PIPELINES: list[dict[str, Any]] = [
    {
        "id": "bootstrap",
        "name": "一键准备（冷启动）",
        "trigger": "手动 / 空库",
        "schedule": "按需",
        "description": "seed 快照 → 清单 → 日历 → 日K → 指数 → 份额 → 折算 → 节点 → 日度记录 → 策略",
        "steps": [
            _step("预热快照", [], [t["name"] for t in TABLES if t["kind"] == "seed"],
                  "ops.seed.load_seed", "只灌空表"),
            _step("ETF 清单", [], ["etfs"], "ops.jobs.refresh_etfs"),
            _step("交易日历", [], ["trade_calendar"], "ops.jobs.refresh_calendar"),
            _step("日线行情", ["etfs"], ["etf_daily"], "ops.jobs.backfill_daily"),
            _step("指数日线", ["indices"], ["index_daily"], "ops.jobs.backfill_index"),
            _step("份额", ["etfs"], ["etf_shares"], "ops.jobs.backfill_shares"),
            _step("折算甄别", ["etf_daily", "etf_shares"], ["etf_share_scale"], "ops.jobs.detect_share_scale"),
            _step("换仓节点", ["etf_daily", "etf_shares", "trade_calendar", "fact_macro_daily"],
                  ["fitted_core_summary", "fitted_core_pick"],
                  "ops.core_backfill.rebuild", "T-1 份额"),
            _step("日度记录", ["fitted_core_summary", "fitted_core_pick", "etf_daily", "fact_macro_daily"],
                  ["fitted_daily_summary", "fitted_daily_pick", "fitted_daily_screen"],
                  "pages.daily.review.build.rebuild_daily + screen.cache.warm"),
            _step("策略实体", ["fitted_core_*", "fitted_daily_*", "fact_macro_daily", "etf_daily"],
                  ["strategy_state", "strategy_holding", "strategy_trade", "strategy_ranking",
                   "strategy_event", "strategy_nav", "strategy_state_daily",
                   "strategy_position_daily", "strategy_trade_ledger", "factor_defense_daily",
                   "strategy_ledger_period", "strategy_ledger_period_meta"],
                  "ops.strategy_sync.sync_all + strategy_ledger.rebuild"),
        ],
    },
    {
        "id": "shares_chain",
        "name": "凌晨份额链",
        "trigger": "定时器",
        "schedule": "每天 00:20（周一至周六）",
        "description": "T+1 份额重拉 + 宏观/防御 override/日度记录/策略读模型全量兜底",
        "steps": [
            _step("日历", ["trade_calendar"], ["trade_calendar"], "raw_jobs.refresh_calendar"),
            _step("份额", ["etfs"], ["etf_shares"], "raw_jobs.backfill_shares", "最近 4 个交易日"),
            _step("宏观", ["etf_daily", "index_daily"], ["fact_macro_daily"],
                  "analytics_backfill.rebuild_macro"),
            _step("防御联动补算", ["fitted_core_*", "fitted_core_override_*", "fact_macro_daily", "etf_daily"],
                  ["fitted_core_override", "fitted_core_override_pick", "fitted_core_summary", "fitted_core_pick"],
                  "core_backfill.heal_overrides", "全历史 walk 仍是当前性能大头"),
            _step("日度记录", ["fitted_core_*", "etf_daily", "fact_macro_daily"],
                  ["fitted_daily_summary", "fitted_daily_pick"], "build.rebuild_daily"),
            _step("筛选快照", ["fitted_daily_summary", "fitted_core_summary"], ["fitted_daily_screen"],
                  "pages.daily.screen.cache.warm"),
            _step("策略/账本", ["fitted_*", "fact_macro_daily", "etf_daily"],
                  ["strategy_*", "factor_defense_daily", "strategy_ledger_period*"],
                  "strategy_sync.sync_all + strategy_ledger.rebuild"),
            _step("宏观广度物化", ["fact_macro_daily", "etf_daily"], ["fact_macro_breadth"],
                  "services.macro_snapshot.materialize_latest"),
        ],
    },
    {
        "id": "close_chain",
        "name": "收盘主链",
        "trigger": "定时器",
        "schedule": "交易日 18:30",
        "description": "日K/指数/份额 → 宏观 → 节点 → 日度记录 → 策略",
        "steps": [
            _step("日历", ["trade_calendar"], ["trade_calendar"], "raw_jobs.refresh_calendar"),
            _step("日K终值", ["etfs"], ["etf_daily"], "raw_jobs.backfill_daily", "16:15 后覆盖盘中快照"),
            _step("指数", ["indices"], ["index_daily"], "raw_jobs.backfill_index"),
            _step("份额补缺", ["etfs"], ["etf_shares"], "raw_jobs.backfill_shares"),
            _step("宏观", ["etf_daily", "index_daily"], ["fact_macro_daily"],
                  "analytics_backfill.rebuild_macro"),
            _step("节点", ["etf_daily", "etf_shares", "trade_calendar", "fact_macro_daily"],
                  ["fitted_core_summary", "fitted_core_pick", "fitted_core_override*"],
                  "core_backfill.rebuild / rebuild_node / heal_overrides"),
            _step("日度记录", ["fitted_core_*", "etf_daily", "fact_macro_daily"],
                  ["fitted_daily_summary", "fitted_daily_pick"], "build.rebuild_daily"),
            _step("筛选快照", ["fitted_daily_summary", "fitted_core_summary"], ["fitted_daily_screen"],
                  "screen.cache.warm"),
            _step("策略/账本", ["fitted_*", "fact_macro_daily"], ["strategy_*", "factor_defense_daily"],
                  "strategy_sync.sync_all + strategy_ledger.rebuild"),
            _step("宏观广度物化", ["fact_macro_daily", "etf_daily"], ["fact_macro_breadth"],
                  "macro_snapshot.materialize_latest"),
        ],
    },
    {
        "id": "late_chain",
        "name": "晚间补链",
        "trigger": "定时器",
        "schedule": "交易日 22:30",
        "description": "等中证指数晚发布后补指数/份额并再次结算",
        "steps": [
            _step("指数", ["indices"], ["index_daily"], "raw_jobs.backfill_index"),
            _step("份额", ["etfs"], ["etf_shares"], "raw_jobs.backfill_shares"),
            _step("宏观", ["etf_daily", "index_daily"], ["fact_macro_daily"],
                  "analytics_backfill.rebuild_macro"),
            _step("节点兜底", ["fitted_core_*", "fact_macro_daily"], ["fitted_core_*"],
                  "core_backfill.heal_overrides"),
            _step("日度/策略", ["fitted_core_*", "etf_daily", "fact_macro_daily"],
                  ["fitted_daily_*", "strategy_*", "factor_defense_daily"],
                  "build.rebuild_daily + strategy_sync.sync_all + strategy_ledger.rebuild"),
        ],
    },
    {
        "id": "calendar_sync",
        "name": "系统日历同步",
        "trigger": "后台线程",
        "schedule": "每 7 天",
        "description": "AkShare/Baidu 中国数据 + 手工政策窗口；部分失败时合并保留旧数据",
        "steps": [
            _step("拉取中国日历", [], ["calendar_events", "calendar_meta"],
                  "data.fetch.calendar_events.fetch_china_calendar"),
            _step("合并政策窗口", ["calendar_events"], ["calendar_events"],
                  "data.fetch.calendar_events.load_policy_events"),
            _step("元信息", [], ["calendar_meta"], "ops.calendar_sync.sync"),
        ],
    },
    {
        "id": "macro_intraday",
        "name": "盘中宏观采样",
        "trigger": "常驻线程",
        "schedule": "交易时段每 15 秒",
        "description": "实时价格合成广度/温度，供今日页市场温度",
        "steps": [
            _step("采样", ["etf_daily", "index_daily", "fact_macro_daily"], ["fact_macro_intraday"],
                  "services.macro_intraday.snapshot"),
        ],
    },
    {
        "id": "read_models",
        "name": "API 读模型缓存",
        "trigger": "API 读穿",
        "schedule": "按需",
        "description": "收盘后缓存 overview/compare 响应；账本重建后整体失效并重建",
        "steps": [
            _step(
                "overview 读穿",
                ["etf_daily", "fact_macro_daily", "strategy_state_daily", "strategy_position_daily",
                 "strategy_state", "strategy_holding", "strategy_nav", "strategy_trade",
                 "strategy_ranking", "fitted_core_summary", "fitted_core_pick", "factor_defense_daily"],
                ["api_read_model"],
                "pages.strategy.router._overview_payload + services.read_model",
                "盘中不缓存，收盘后读穿",
            ),
            _step(
                "compare 读穿",
                ["strategy_state_daily", "strategy_position_daily", "strategy_nav", "strategy_holding",
                 "strategy_event", "etf_daily", "fact_macro_daily", "factor_defense_daily"],
                ["api_read_model"],
                "pages.strategy.router._compare_payload + services.read_model",
                "按 start/end 区间缓存，最多保留 20 个区间",
            ),
            _step(
                "节点/账本读穿",
                ["strategy_state", "strategy_holding", "strategy_trade", "strategy_event",
                 "strategy_state_daily", "strategy_position_daily", "strategy_trade_ledger",
                 "strategy_nav", "etf_daily", "etfs"],
                ["api_read_model"],
                "pages.strategy.router._nodes_payload / _ledger_payload",
                "按策略+区间缓存；每个策略最多保留 20 个区间",
            ),
            _step(
                "revision",
                ["strategy_state_daily", "strategy_position_daily", "strategy_trade_ledger"],
                ["app_meta"],
                "ops.strategy_ledger.rebuild → services.read_model.bump_read_models",
                "写统一 data_revision 并清空旧缓存，API 只读一行",
            ),
        ],
    },
    {
        "id": "live_preview",
        "name": "盘中预演（只读）",
        "trigger": "今日页请求",
        "schedule": "交易时段 60 秒缓存",
        "description": "实时现价合成今日K线，计算临时目标；不写库、不改变官方节点",
        "steps": [
            _step("预演", ["etf_daily", "etf_shares", "fact_macro_daily", "fitted_core_summary",
                          "fitted_core_pick", "strategy_state_daily", "strategy_position_daily"], [],
                  "pages.daily.live.preview.build_picks", "页面标注盘中预估，收盘确认"),
        ],
    },
    {
        "id": "manual_jobs",
        "name": "数据任务页手动任务",
        "trigger": "手动",
        "schedule": "按需",
        "description": "jobs 页逐项补数据/重建；与定时链共用幂等步骤",
        "steps": [
            _step("日K", ["etfs"], ["etf_daily"], "raw_jobs.backfill_daily"),
            _step("指数", ["indices"], ["index_daily"], "raw_jobs.backfill_index"),
            _step("份额", ["etfs"], ["etf_shares"], "raw_jobs.backfill_shares"),
            _step("日历", [], ["trade_calendar"], "raw_jobs.refresh_calendar"),
            _step("节点", ["etf_daily", "etf_shares", "fact_macro_daily"], ["fitted_core_*"],
                  "core_backfill.rebuild"),
            _step("日度记录", ["fitted_core_*", "etf_daily"], ["fitted_daily_*", "fitted_daily_screen"],
                  "build.rebuild_daily + screen.cache.warm"),
        ],
    },
]


def _api(
    method: str,
    path: str,
    name: str,
    handler: str,
    reads: list[str] | None = None,
    writes: list[str] | None = None,
    description: str = "",
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": f"{method} {path}",
        "method": method,
        "path": path,
        "name": name,
        "handler": handler,
        "reads": reads or [],
        "writes": writes or [],
        "description": description,
    }
    return item


APIS: list[dict[str, Any]] = [
    _api("GET", "/api/etfs", "ETF 清单", "pages.etf.router.list_etfs",
         ["etfs", "etf_daily", "etf_shares"], description="全量清单 + K线/份额覆盖状态"),
    _api("GET", "/api/etfs/quotes", "批量实时行情", "pages.etf.router.etf_quotes", [],
         description="腾讯现价；不读库"),
    _api("GET", "/api/etfs/{code}/kline", "标的K线", "pages.etf.router.etf_kline", ["etf_daily"]),
    _api("GET", "/api/etfs/{code}/shares", "标的份额", "pages.etf.router.etf_shares", ["etf_shares"]),
    _api("GET", "/api/etfs/{code}/macd-states", "标的MACD状态", "pages.etf.router.etf_macd_states",
         ["etf_daily"]),
    _api("GET", "/api/macro/overview", "宏观总览", "pages.macro.router.overview",
         ["fact_macro_daily", "fact_macro_breadth", "index_daily", "etf_daily"]),
    _api("GET", "/api/macro/live", "盘中宏观", "pages.macro.router.live",
         ["fact_macro_intraday", "fact_macro_daily", "index_daily", "etf_daily"]),
    _api("GET", "/api/macro/live/summary", "盘中宏观轻量", "pages.macro.router.live_summary",
         ["fact_macro_intraday", "fact_macro_daily", "index_daily", "etf_daily"]),
    _api("GET", "/api/strategies/overview", "三策略今日总览", "pages.strategy.router.overview",
         ["api_read_model", "app_meta", "etf_daily", "fact_macro_daily", "etfs",
          "strategy_state_daily", "strategy_position_daily", "strategy_state", "strategy_holding",
          "strategy_nav", "strategy_trade", "strategy_ranking", "fitted_core_summary",
          "fitted_core_pick", "factor_defense_daily"],
         ["api_read_model"]),
    _api("GET", "/api/strategies/compare", "策略对比", "pages.strategy.router.compare",
         ["api_read_model", "app_meta", "strategy_state_daily", "strategy_position_daily",
          "strategy_nav", "strategy_holding", "strategy_event", "etf_daily", "fact_macro_daily",
          "factor_defense_daily"],
         ["api_read_model"]),
    _api("GET", "/api/strategies/compare/meta", "对比缓存版本", "pages.strategy.router.compare_meta",
         ["app_meta", "strategy_nav"]),
    _api("GET", "/api/strategies/ledger", "周/月账本汇总", "pages.strategy.router.ledger_summary",
         ["strategy_ledger_period", "strategy_ledger_period_meta", "strategy_state_daily",
          "strategy_position_daily", "strategy_trade_ledger", "etfs"]),
    _api("GET", "/api/strategies/{id}/ledger", "单策略日度账本", "pages.strategy.router.ledger",
         ["api_read_model", "app_meta", "strategy_state_daily", "strategy_position_daily",
          "strategy_trade_ledger", "etfs"],
         ["api_read_model"]),
    _api("GET", "/api/strategies/{id}/nodes", "单策略节点", "pages.strategy.router.nodes",
         ["api_read_model", "app_meta", "strategy_state", "strategy_holding", "strategy_trade",
          "strategy_event", "strategy_ranking", "strategy_nav", "etfs"],
         ["api_read_model"]),
    _api("GET", "/api/strategies/{id}/events", "单策略事件", "pages.strategy.router.events",
         ["strategy_event"]),
    _api("GET", "/api/strategies/{id}/today", "单策略今日", "pages.strategy.router.today",
         ["strategy_state_daily", "strategy_position_daily", "strategy_nav", "strategy_ranking",
          "fitted_core_pick", "factor_defense_daily", "etf_daily", "etfs"]),
    _api("GET", "/api/strategies/{id}/nav", "单策略净值", "pages.strategy.router.nav",
         ["strategy_nav"]),
    _api("GET", "/api/strategies/{id}/ranking", "单策略排名", "pages.strategy.router.ranking",
         ["strategy_ranking"]),
    _api("GET", "/api/dailypick/days", "日度记录列表", "pages.daily.router.days",
         ["fitted_daily_summary"]),
    _api("GET", "/api/dailypick/days/{signal_date}", "日度记录详情", "pages.daily.router.day_detail",
         ["fitted_daily_summary", "fitted_daily_pick", "etfs"]),
    _api("GET", "/api/dailypick/days/{signal_date}/screen", "筛选漏斗/全量排名",
         "pages.daily.router.day_screen",
         ["fitted_daily_screen", "fitted_daily_summary", "fitted_daily_pick",
          "fitted_core_summary", "fitted_core_pick"]),
    _api("GET", "/api/dailypick/live", "盘中预演", "pages.daily.router.live_day",
         ["etf_daily", "etf_shares", "fact_macro_daily", "fitted_core_summary", "fitted_core_pick"]),
    _api("GET", "/api/dailypick/live/ranking", "盘中全量排名", "pages.daily.router.live_ranking",
         ["etf_daily", "etf_shares", "fact_macro_daily", "fitted_core_summary", "fitted_core_pick"]),
    _api("GET", "/api/dailypick/live/refresh/status", "盘中刷新状态",
         "pages.daily.router.live_refresh_status", [], description="只读内存任务状态"),
    _api("GET", "/api/dailypick/defense", "防御篮子预览", "pages.daily.router.defense_preview",
         ["fact_macro_daily", "etf_daily", "etfs", "factor_defense_daily"]),
    _api("GET", "/api/dailypick/defense/history", "防御历史区间", "pages.daily.router.defense_history",
         ["fact_macro_daily", "etf_daily"]),
    _api("GET", "/api/dailypick/core", "当前 core 节点", "pages.daily.router.core_snapshot",
         ["fitted_core_summary", "fitted_core_pick", "etf_daily"]),
    _api("GET", "/api/dailypick/nodes", "节点列表", "pages.daily.router.node_list",
         ["fitted_core_summary", "fitted_core_pick", "etf_daily"]),
    _api("GET", "/api/dailypick/nodes/{signal}", "节点详情", "pages.daily.router.node_detail",
         ["fitted_core_summary", "fitted_core_pick", "factor_core_daily", "etf_daily"]),
    _api("GET", "/api/dailypick/timeline", "持仓时间线", "pages.daily.router.holding_timeline",
         ["fitted_core_summary", "fitted_core_pick", "etf_daily"]),
    _api("GET", "/api/dailypick/status", "日度重建状态", "pages.daily.router.rebuild_status", [],
         description="只读内存任务状态"),
    _api("GET", "/api/dailypick/core/status", "节点重建状态", "pages.daily.router.core_status", [],
         description="只读内存任务状态"),
    _api("GET", "/api/calendar", "系统日历", "pages.calendar.router.calendar",
         ["calendar_events", "calendar_meta", "trade_calendar"]),
    _api("GET", "/api/calendar/refresh/status", "日历刷新状态", "pages.calendar.router.refresh_status",
         [], description="只读内存任务状态"),
    _api("POST", "/api/calendar/refresh", "手动刷新日历", "pages.calendar.router.refresh",
         [], ["calendar_events", "calendar_meta"]),
    _api("GET", "/api/data/jobs", "数据任务列表", "pages.jobs.router.jobs",
         ["etfs", "etf_daily", "etf_shares", "index_daily", "fact_macro_daily",
          "fitted_core_summary", "fitted_daily_summary", "strategy_state_daily"]),
    _api("GET", "/api/data/bootstrap", "一键准备状态", "pages.jobs.router.bootstrap_status",
         ["etfs", "etf_daily", "etf_shares", "trade_calendar", "index_daily", "fact_macro_daily",
          "fitted_core_summary", "fitted_daily_summary", "strategy_state_daily"]),
    _api("GET", "/api/data/schedules", "定时任务定义/状态", "pages.jobs.router.schedules",
         ["trade_calendar", "fitted_daily_summary", "fitted_core_pick"]),
    _api("POST", "/api/data/jobs", "启动手动数据任务", "pages.jobs.router.start_job", [],
         ["etf_daily", "index_daily", "etf_shares", "trade_calendar", "etf_share_scale",
          "fact_macro_daily", "fitted_core_*", "fitted_daily_*"]),
    _api("POST", "/api/data/bootstrap", "启动一键准备", "pages.jobs.router.bootstrap", [],
         ["etfs", "etf_daily", "etf_shares", "etf_share_scale", "trade_calendar", "indices",
          "index_daily", "fact_macro_daily", "fitted_core_*", "fitted_daily_*", "fitted_daily_screen",
          "strategy_*"]),
    _api("POST", "/api/dailypick/rebuild", "重建日度记录", "pages.daily.router.rebuild", [],
         ["fitted_daily_summary", "fitted_daily_pick", "fitted_daily_screen", "strategy_*"]),
    _api("POST", "/api/dailypick/core/rebuild", "重建节点", "pages.daily.router.core_rebuild", [],
         ["fitted_core_*", "fitted_daily_*", "strategy_*"]),
    _api("GET", "/api/dataset/summary", "数据覆盖摘要", "pages.etf.router.dataset_summary",
         ["etfs", "etf_daily", "etf_shares", "index_daily", "trade_calendar"]),
    _api("GET", "/api/dataset/indices", "指数覆盖", "pages.etf.router.dataset_indices",
         ["indices", "index_daily"]),
    _api("GET", "/api/architecture", "数据架构", "pages.architecture.router.architecture", []),
    _api("POST", "/api/architecture/read-model/clear", "清空读模型",
         "pages.architecture.router.clear_read_model", ["app_meta"], ["api_read_model"],
         description="只清可重建缓存，不动事实/账本"),
]


def _page(route: str, name: str, apis: list[str], description: str = "") -> dict[str, Any]:
    return {"route": route, "name": name, "apis": apis, "description": description}


PAGES: list[dict[str, Any]] = [
    _page("/", "首页", [], "静态说明页，不读数据"),
    _page("/macro", "宏观总览", ["GET /api/macro/overview", "GET /api/macro/live"],
          "K线/MA250、breadth60、MA60 水位；只读因子，不含策略持仓"),
    _page("/strategy/today", "策略 · 今日", [
        "GET /api/strategies/overview", "GET /api/dailypick/live",
        "GET /api/dailypick/days", "GET /api/dailypick/days/{signal_date}/screen",
        "GET /api/dailypick/live/ranking", "GET /api/dailypick/core",
        "GET /api/macro/live/summary", "GET /api/dailypick/defense",
        "GET /api/etfs/quotes", "GET /api/dailypick/live/refresh/status",
        "GET /api/strategies/{id}/events",
    ], "今日页只展示 core + defense；gated 保留在 Trades/Compare"),
    _page("/strategy/trades", "策略 · 交易记录", [
        "GET /api/strategies/ledger", "GET /api/strategies/{id}/ledger",
        "GET /api/strategies/{id}/nodes", "GET /api/strategies/{id}/events",
        "GET /api/dailypick/defense", "GET /api/dailypick/nodes/{signal}",
    ], "周/月账本 + 单策略决策段；?view=detail 保留旧节点对比"),
    _page("/strategy/backtest", "策略 · 策略对比", [
        "GET /api/strategies/compare", "GET /api/strategies/compare/meta",
    ], "三策略 + HS300；compare 由 api_read_model 读穿缓存"),
    _page("/etfs", "标的总览", ["GET /api/etfs"]),
    _page("/etf/:code", "标的详情", [
        "GET /api/etfs", "GET /api/etfs/{code}/kline",
        "GET /api/etfs/{code}/shares", "GET /api/etfs/{code}/macd-states",
    ]),
    _page("/calendar", "系统日历", [
        "GET /api/calendar", "GET /api/calendar/refresh/status", "POST /api/calendar/refresh",
    ]),
    _page("/factors", "因子说明", ["GET /api/dailypick/defense"], "因子口径与实时防御篮子预览"),
    _page("/jobs", "运维 · 数据任务", [
        "GET /api/data/jobs", "GET /api/data/bootstrap", "GET /api/dailypick/status",
        "GET /api/dailypick/core/status", "GET /api/etfs", "POST /api/data/jobs",
        "POST /api/data/bootstrap", "POST /api/dailypick/rebuild",
        "POST /api/dailypick/core/rebuild",
    ]),
    _page("/schedules", "运维 · 定时任务", ["GET /api/data/schedules"]),
    _page("/architecture", "运维 · 数据架构", [
        "GET /api/architecture", "POST /api/architecture/read-model/clear",
    ]),
]


def _table_names() -> list[str]:
    return [table["name"] for table in TABLES]


def _expand(names: list[str], known: set[str]) -> list[str]:
    """把 `fitted_core_*` 这类前缀展开成真实表名；保持声明顺序、去重。"""
    out: list[str] = []
    for name in names:
        if name.endswith("*"):
            prefix = name[:-1]
            matched = [item for item in _table_names() if item.startswith(prefix)]
        else:
            matched = [name]
        for item in matched:
            if item in known and item not in out:
                out.append(item)
    return out


def payload() -> dict[str, Any]:
    """返回页面需要的完整 spec + 反向索引（页面/接口/表/链路）。"""
    known = set(_table_names())
    tables = {
        table["name"]: {**table, **TABLE_META.get(table["name"], {"role": "raw"}),
                        "producers": [], "readers": [], "pages": []}
        for table in TABLES
    }
    apis: dict[str, dict[str, Any]] = {}
    for api in APIS:
        reads = _expand(api["reads"], known)
        writes = _expand(api["writes"], known)
        apis[api["id"]] = {**api, "reads": reads, "writes": writes, "pages": []}
    pages = {page["route"]: {**page, "tables": [], "api_details": []} for page in PAGES}

    pipelines: list[dict[str, Any]] = []
    for pipeline in PIPELINES:
        steps = [
            {
                **step,
                "reads": _expand(step["reads"], known),
                "writes": _expand(step["writes"], known),
            }
            for step in pipeline["steps"]
        ]
        pipelines.append({**pipeline, "steps": steps})
        for step in steps:
            for name in step["writes"]:
                tables[name]["producers"].append(
                    {"pipeline": pipeline["id"], "pipeline_name": pipeline["name"], "step": step["name"]}
                )
    for api in apis.values():
        for name in api["reads"] + api["writes"]:
            tables[name]["readers"].append(api["id"])
    for page in pages.values():
        table_names: set[str] = set()
        for api_id in page["apis"]:
            api = apis.get(api_id)
            if api is None:
                continue
            api["pages"].append(page["route"])
            page["api_details"].append({"id": api_id, "name": api["name"], "reads": api["reads"]})
            table_names.update(api["reads"] + api["writes"])
        page["tables"] = sorted(table_names)
        for name in page["tables"]:
            tables[name]["pages"].append(page["route"])

    for table in tables.values():
        table["producers"] = sorted(table["producers"], key=lambda x: (x["pipeline"], x["step"]))
        table["readers"] = sorted(set(table["readers"]))
        table["pages"] = sorted(set(table["pages"]))

    return {
        "layers": LAYERS,
        "tables": [tables[table["name"]] for table in TABLES],
        "apis": [apis[api["id"]] for api in APIS],
        "pages": [pages[page["route"]] for page in PAGES],
        "pipelines": pipelines,
        "counts": {
            "tables": len(TABLES),
            "apis": len(APIS),
            "pages": len(PAGES),
            "pipelines": len(PIPELINES),
        },
    }
