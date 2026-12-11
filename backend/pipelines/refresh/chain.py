"""收盘/凌晨刷新链的具体步骤: 行情/指数/份额 → 进攻策略节点 → 日度记录。

与调度槽位解耦: 这里只回答"这一趟该做什么并做到哪一步", 由 ops/scheduler 决定
"什么时刻做"并把阶段与进度写进运行时状态。每步都幂等, 失败由调度层统一冷却重试。
"""

from __future__ import annotations

from bisect import bisect_left
from datetime import datetime
from typing import Any, Callable, Optional

from domains.macro import snapshot as macro_snapshot
from domains.marketdata.repositories import adjustments as adjust_repo
from domains.scoring import features
from domains.scoring.core import rebalance
from domains.scoring.core import score as core
from domains.scoring.core import store as core_store
from domains.shared.db import get_conn
from domains.strategy import defense
from legacy.daily_review import attribution
from pages.strategy.today.screen import cache
from pipelines.build import core_nodes as core_backfill
from pipelines.build import daily_records as build
from pipelines.build import macro_facts as analytics_backfill
from pipelines.build import qfq_repair, strategy_sync
from pipelines.fetch import jobs as raw_jobs

SETTLE_TAIL_DAYS = 2  # 每晚兜底重算最后两个交易日: 前一晚结算 + 当晚建行
SHARES_RESYNC_DAYS = 4  # 与 Resonance 手工同步同口径: 覆盖滞后/回补的最近四日
INDEX_HEAL_DAYS = 5  # 指数晚于收盘发布: 最近五日缺指数收益的结算行要补算

Report = Callable[[Optional[str], Optional[str]], None]  # (stage, detail)
Progress = Callable[[int, int, str], None]


def _progress(report: Report, stage: str) -> Progress:
    def cb(done: int, total: int, msg: str) -> None:
        report(stage, f"{msg} ({done}/{total})")

    return cb


def _last_daily(conn: Any) -> str | None:
    row = conn.execute("SELECT MAX(date) FROM etf_daily").fetchone()
    return row[0] if row and row[0] else None


def _has_universe(conn: Any) -> bool:
    """空库(或清单还没拉过)时整条链无事可做, 直接跳过, 避免空跑份额抓取。"""
    return conn.execute("SELECT 1 FROM etfs LIMIT 1").fetchone() is not None


def _has_bar(conn: Any, day: str) -> bool:
    return conn.execute("SELECT 1 FROM etf_daily WHERE date = ? LIMIT 1", (day,)).fetchone() is not None


def _core_stale_node(conn: Any, calendar: list[str], last_bar: str) -> str | None:
    """最早的缺失/旧规则节点；节点日必须有行情，否则等下一晚。"""
    nodes = rebalance.rebalance_nodes(calendar, core.CORE_ANCHOR, last_bar)
    if not nodes or not _has_bar(conn, nodes[-1]):
        return None
    existing = {
        str(row["signal_date"])[:10]
        for row in core_store.list_nodes(conn, end=last_bar)
    }
    missing = [node for node in nodes if node not in existing]
    if missing and existing and missing[0] == nodes[0]:
        # 2015-01-05 是网格锚点: 第一次决策需要前序数据, 重建只产出 2015-01-12 起的节点。
        # 锚点本身永远不在库中, 不能因此每晚都从 2015 全量重算（1C2G 上约 30 分钟）。
        missing = missing[1:]
    if missing:
        return missing[0]
    for row in core_store.list_nodes(conn, start=nodes[0], end=last_bar):
        if row.get("rule_version") != core_backfill.RULE_VERSION:
            return str(row["signal_date"])[:10]
    return None


def _final_node_needs_rebuild(conn: Any, calendar: list[str], last_bar: str) -> bool:
    """当天正是换仓节点、节点已落库且已过 16:15 终值时刻 → 可能按盘中快照算过, 需按收盘价重算。"""
    if not raw_jobs.final_bar_ready():
        return False
    nodes = rebalance.rebalance_nodes(calendar, core.CORE_ANCHOR, last_bar)
    return bool(nodes) and nodes[-1] == last_bar and core_store.node_at(conn, last_bar) == last_bar


def _shares_through(conn: Any) -> str | None:
    row = conn.execute("SELECT MAX(date) FROM etf_shares").fetchone()
    return row[0] if row and row[0] else None


def node_to_complete(conn: Any, calendar: list[str], last_bar: str) -> str | None:
    """旧库兼容: 节点未标记完成且 T 日份额已落地时，返回要补算的节点日。

    正式 core 已改为 T-1 份额决策并标记 complete=True，正常不会触发；保留给旧库/异常节点。
    """
    nodes = rebalance.rebalance_nodes(calendar, core.CORE_ANCHOR, last_bar)
    if not nodes:
        return None
    node = nodes[-1]
    if core_store.node_at(conn, last_bar) != node:
        return None
    if core_store.node_complete(conn, node):
        return None
    through = _shares_through(conn)
    return node if through and through >= node else None


def _index_lagging(conn: Any, days: list[str], last_bar: str) -> list[str]:
    """最近几日已结算却缺指数收益: 快照可能跑在中证指数落库之前。

    只检查指数现在已有行情的日子, 避免指数长期缺失时每晚重复重算。
    """
    window = days[-INDEX_HEAL_DAYS:]
    rows = conn.execute(
        "SELECT s.signal_date FROM fitted_daily_summary s"
        " WHERE s.signal_date >= ? AND s.signal_date <= ?"
        " AND s.next_signal IS NOT NULL AND s.next_signal <= ?"
        " AND (s.index_returns_json IS NULL OR s.index_returns_json IN ('{}', ''))"
        " AND EXISTS (SELECT 1 FROM index_daily i WHERE i.code = ? AND i.date = s.next_signal)"
        " ORDER BY s.signal_date",
        (window[0], last_bar, last_bar, attribution.HS300_CODE),
    ).fetchall()
    return [r["signal_date"] for r in rows]


def records_start(conn: Any, calendar: list[str], last_bar: str) -> str | None:
    """有缺口从缺口前一日重算(顺带结算前一日), 否则兜底重算最后两个交易日;
    最近几日若缺指数收益(指数晚于收盘发布), 起点前移到最早那天。"""
    days = [d for d in calendar if build.DEFAULT_START <= d <= last_bar]
    if not days:
        return None
    existing = {
        r["signal_date"]
        for r in conn.execute(
            "SELECT signal_date FROM fitted_daily_summary WHERE signal_date BETWEEN ? AND ?",
            (days[0], last_bar),
        )
    }
    missing = [d for d in days if d not in existing]
    start = days[max(0, bisect_left(days, missing[0]) - 1)] if missing else days[-min(SETTLE_TAIL_DAYS, len(days))]
    lagging = _index_lagging(conn, days, last_bar)
    return min(start, lagging[0]) if lagging else start


def _rebuild_records(
    conn: Any,
    calendar: list[str],
    last_bar: str,
    report: Report,
    start: str | None = None,
) -> int:
    start = start or records_start(conn, calendar, last_bar)
    if not start:
        return 0
    report("records", f"重算 {start} → {last_bar}")
    result = build.rebuild(conn, start_date=start, end_date=last_bar, on_progress=_progress(report, "records"))
    return int(result.get("days") or 0)


def _refresh_etf_list(report: Report) -> None:
    """刷新清单：新增标的入库，长期缺席的标的标记退市；失败不阻断行情链。"""
    report("etfs", "刷新 ETF 清单")
    try:
        result = raw_jobs.refresh_etf_list()
    except Exception as e:  # noqa: BLE001 - 清单来源失败时保留存量，行情链继续
        report("etfs", f"清单刷新失败({e})，沿用存量清单")
        return
    if result.get("error"):
        report("etfs", f"{result['error']}，沿用存量清单")
        return
    if result.get("added") or result.get("delisted"):
        report("etfs", f"新增 {result.get('added', 0)} 只，退市 {result.get('delisted', 0)} 只")


def _warm_screen(conn: Any, day: str, report: Report) -> None:
    """记录/节点刚重算过, 落盘筛选快照已失效; 先算好, 页面左卡打开时不必再等一次冷算。"""
    report("screen", f"预热 {day} 筛选快照")
    try:
        cache.warm(conn, day)
    except Exception as e:  # noqa: BLE001 - 预热失败不影响主链, 页面首次打开会自行重算
        report("screen", f"预热失败({e}), 页面首次打开时重算")


def _refresh_strategy_layer(
    conn: Any,
    report: Report,
    macro: dict[str, Any] | None = None,
    since: str | None = None,
) -> None:
    """节点/日度记录落库后刷新 L3 策略读模型, 保证三个 tab 同一事实源。"""
    report("strategy", "同步三策略实体")
    strategy_sync.sync_all(conn, macro=macro, since=since)
    # 日度广度物化一次，宏观页不再每次请求重算全历史。
    report("macro_breadth", "物化 MA60 水位快照")
    macro_snapshot.materialize_latest(conn, force=True)
    # 日 K 更新后后台预热防御篮子，避免首个页面请求等一次全量计算。
    defense.warm_async()


def close_chain(report: Report) -> dict[str, Any]:
    """收盘主链: 行情/指数/份额 → 节点 → 日度记录; 未到收盘/未发布时提前结束。

    16:15 之后会重拉当天 K 线终值(覆盖盘中快照), 当天若正是换仓节点则按收盘价重算节点。
    """
    conn = get_conn()
    if not _has_universe(conn):
        return {"skipped": "ETF 清单为空, 请先在数据任务页执行一键准备"}
    report("calendar", None)
    raw_jobs.refresh_calendar()
    calendar = features.trading_days(conn)
    today = datetime.now().strftime("%Y-%m-%d")
    if not calendar:
        return {"skipped": "交易日历为空"}
    _refresh_etf_list(report)
    if today > calendar[-1]:
        return {"skipped": f"交易日历未更新到 {today}", "calendar_end": calendar[-1]}
    if today not in calendar:
        return {"skipped": "非交易日"}

    last_bar = _last_daily(conn)
    if last_bar is None or last_bar < today or raw_jobs.final_bar_ready():
        report("daily", "增量抓取日K" if last_bar is None or last_bar < today else "重拉当日K线终值")
        raw_jobs.backfill_daily(on_progress=_progress(report, "daily"))
        last_bar = _last_daily(conn)

    # 指数每晚都补: 中证官方当天数据常在收盘之后才发布。
    report("index", "增量抓取指数日线")
    raw_jobs.backfill_index(on_progress=_progress(report, "index"))

    # 份额(T+1 发布): 已覆盖日期自动跳过, 当天没发布就只多一次空请求。
    report("shares", "补齐缺失份额")
    raw_jobs.backfill_shares(on_progress=_progress(report, "shares"))

    if last_bar is None or last_bar < today:
        return {"skipped": "今日行情尚未发布", "last_bar": last_bar}

    record_start = records_start(conn, calendar, last_bar)
    core_start = _core_stale_node(conn, calendar, last_bar)
    adjust_since = adjust_repo.rebuild_since(conn)
    adjust_inline = bool(adjust_since and qfq_repair.should_rebuild_inline(calendar, adjust_since, last_bar))
    if adjust_since and adjust_inline:
        record_start = adjust_since if not record_start else min(record_start, adjust_since)
        core_start = adjust_since if not core_start else min(core_start, adjust_since)
        report("adjust", f"qfq 修正内联重算 {adjust_since} → {last_bar}")
    elif adjust_since:
        report("adjust", f"qfq 修正窗口过大, 需影子重建: {adjust_since}")
    since = min(
        [day for day in (record_start, core_start) if day] or [last_bar]
    )

    # 只重建 since 起的宏观窗口；gated 状态和防御读模型共用这份结果。
    report("macro", f"重建宏观 {since} → {last_bar}")
    macro = analytics_backfill.rebuild_macro(conn, start=since, end=last_bar)

    core_written = 0
    if core_start:
        report("core", f"增量重算节点 {core_start} → {last_bar}")
        result = core_backfill.rebuild(
            conn, start=core_start, end=last_bar, on_progress=_progress(report, "core")
        )
        core_written = int(result.get("written") or 0)
        calendar = features.trading_days(conn)
    elif _final_node_needs_rebuild(conn, calendar, last_bar):
        report("core", f"{last_bar} 当日节点按收盘终值重算")
        core_backfill.rebuild_node(conn, last_bar)
        core_written += 1

    heal = node_to_complete(conn, calendar, last_bar)
    if heal:
        report("core", f"{heal} 旧节点未完成, 兜底重算")
        core_backfill.rebuild_node(conn, heal)
        core_written += 1
        since = min(since, heal)

    record_days = _rebuild_records(conn, calendar, last_bar, report, start=record_start)
    _warm_screen(conn, last_bar, report)
    if adjust_inline:
        prev = cache.previous_trading_day(conn, last_bar)
        if prev:
            cache.warm(conn, prev)
    _refresh_strategy_layer(conn, report, macro=macro, since=since)
    if adjust_inline:
        with conn:
            adjust_repo.clear_rebuild_since(conn)
    report(None, None)
    return {"last_bar": last_bar, "core_nodes": core_written, "record_days": record_days}


def shares_chain(report: Report) -> dict[str, Any]:
    """凌晨份额链: 重拉最近 N 个交易日份额 → 补算节点日份额缺失的节点 → 重算最近交易日记录。"""
    conn = get_conn()
    if not _has_universe(conn):
        return {"skipped": "ETF 清单为空, 请先在数据任务页执行一键准备"}
    last_bar = _last_daily(conn)
    if last_bar is None:
        return {"skipped": "尚无日K, 请先执行一键准备"}
    report("calendar", None)
    raw_jobs.refresh_calendar()
    calendar = features.trading_days(conn)
    _refresh_etf_list(report)
    report("shares", f"重拉最近 {SHARES_RESYNC_DAYS} 个交易日份额")
    raw_jobs.backfill_shares(on_progress=_progress(report, "shares"), recent_days=SHARES_RESYNC_DAYS, end_date=last_bar)
    report("adjust", "抽查复权事件")
    raw_jobs.audit_adjustments(on_progress=_progress(report, "adjust"))
    # 份额链也可能承担收盘链失败后的兜底：只重建最近的宏观/节点窗口。
    record_start = records_start(conn, calendar, last_bar)
    heal = node_to_complete(conn, calendar, last_bar)
    adjust_since = adjust_repo.rebuild_since(conn)
    adjust_inline = bool(adjust_since and qfq_repair.should_rebuild_inline(calendar, adjust_since, last_bar))
    if adjust_since and adjust_inline:
        record_start = adjust_since if not record_start else min(record_start, adjust_since)
        report("adjust", f"qfq 修正内联重算 {adjust_since} → {last_bar}")
    elif adjust_since:
        report("adjust", f"qfq 修正窗口过大, 需影子重建: {adjust_since}")
    since = min(
        [day for day in (record_start, heal) if day] or [last_bar]
    )
    report("macro", f"重建宏观 {since} → {last_bar}")
    macro = analytics_backfill.rebuild_macro(conn, start=since, end=last_bar)
    nodes = 0
    if heal:
        report("core", f"{heal} 旧节点未完成, 兜底重算")
        core_backfill.rebuild_node(conn, heal)
        nodes = 1
    if adjust_inline and adjust_since:
        report("core", f"qfq 修正重算节点 {adjust_since} → {last_bar}")
        result = core_backfill.rebuild(
            conn, start=adjust_since, end=last_bar, on_progress=_progress(report, "core")
        )
        nodes += int(result.get("written") or 0)
    record_days = _rebuild_records(conn, calendar, last_bar, report, start=record_start)
    _warm_screen(conn, last_bar, report)
    if adjust_inline:
        prev = cache.previous_trading_day(conn, last_bar)
        if prev:
            cache.warm(conn, prev)
    _refresh_strategy_layer(conn, report, macro=macro, since=since)
    if adjust_inline:
        with conn:
            adjust_repo.clear_rebuild_since(conn)
    report(None, None)
    return {
        "last_bar": last_bar,
        "record_days": record_days,
        "shares_days": SHARES_RESYNC_DAYS,
        "core_nodes": nodes,
    }
