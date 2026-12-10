"""盘中 进攻策略预演: 用腾讯现价合成今日未收盘K线, 复用 进攻策略评分, 结果不落库。

腾讯日K接口收盘后才返回当日K线, 盘中"今天若换仓会持有谁"只能拿实时现价临时拼
一根 bar 提前算一遍: close=现价, open/high/low/volume 取当日行情。份额与沪深300
仍截止上一交易日(当日不可得), 与收盘后的正式节点可能存在细微差异。

持仓语义与收盘一致: 今天不是换仓节点时沿用上一节点持仓; 是节点日则按 attack
排名与缓冲带(已持有排名≤15 继续持有)给出目标持仓。

缓存分两级: 评分/持仓预演交易时段 60 秒重算一次(现价每 15 秒由行情接口负责,
策略层不必更勤); 全量排名行(含因子拆解, 单份约 3MB)10 分钟一批, 「手动全量
拉取」可立即重建。与周度页"当周实时行情"同一纪律: 实时数据只用于展示, 绝不写
入历史表。
"""

from __future__ import annotations

import sqlite3
import threading
import time
from datetime import datetime
from typing import Any

from domains.contracts import BASELINE_TOP
from domains.marketdata.kline import states as macd_states
from domains.marketdata.sources import realtime
from domains.scoring import features
from domains.scoring.core import decisions as core_decisions
from domains.scoring.core import rebalance
from domains.scoring.core import score as core
from domains.scoring.descriptors import cross_section, slices
from domains.scoring.reasons import attack as attack_reason
from domains.shared.config import HTTP_TIMEOUT
from pages.strategy.today.live import context, rows

LIVE_TTL_SEC = 60  # 评分/持仓预演: 交易时段每分钟重算; 现价列由行情接口 15 秒轮询
LIVE_IDLE_TTL_SEC = 300  # 非交易时段行情不再变, 降频重算
LIVE_INCOMPLETE_TTL_SEC = 15  # 行情不完整时不缓存满 60 秒, 下一轮行情回填后尽快重试
LIVE_QUOTE_MIN_COVERAGE = 0.95  # 行情缺失超过 5% 时不出目标: 残缺池会把“没报价”误判成“该卖”
RANKING_TTL_SEC = 600  # 全量排名行(含因子拆解): 10 分钟一批, 手动刷新立即重建
LIVE_RULE_VERSION = "attack-live-v1"

TODAY_TOP_N = 10  # 左卡「今日 TOP」对照列表: 覆盖买入区(前 5)与缓冲带(前 15)的前段

_guard = threading.Lock()
_compute_lock = threading.Lock()  # 冷缓存只允许一个线程做全市场预演, 其余等结果/读旧快照
_compute_cache: dict[str, Any] = {"date": None, "stamp": 0.0, "data": None}
_picks_cache: dict[str, Any] = {"date": None, "stamp": 0.0, "data": None}
_ranking_cache: dict[str, Any] = {"date": None, "stamp": 0.0, "data": None}


def _ttl() -> int:
    return LIVE_TTL_SEC if realtime.is_trading_time() else LIVE_IDLE_TTL_SEC


def _now_meta() -> dict[str, Any]:
    """非实时分支也要带时钟状态，前端才能显示“当前是几点、是否交易中”。"""
    return {"is_trading": realtime.is_trading_time(), "server_now": int(time.time())}


def _decorate(data: dict[str, Any], stamp: float, ttl: int) -> dict[str, Any]:
    """给缓存响应补新鲜的服务端时钟与缓存到期时间；不写回缓存。"""
    now = time.time()
    computed_at_ms = int(stamp * 1000)
    return {
        **data,
        "server_now": int(now),
        "server_now_ms": int(now * 1000),
        "computed_at_ms": computed_at_ms,
        "expires_at_ms": computed_at_ms + ttl * 1000,
        "ttl_sec": ttl,
    }


def _cached(cache: dict[str, Any], day: str, ttl: int) -> dict[str, Any] | None:
    with _guard:
        if cache["date"] == day and time.time() - cache["stamp"] < ttl:
            return _decorate(dict(cache["data"]), float(cache["stamp"]), ttl)
    return None


def _store(cache: dict[str, Any], day: str, data: dict[str, Any], ttl: int) -> dict[str, Any]:
    with _guard:
        stamp = time.time()
        cache.update(date=day, stamp=stamp, data=data)
    return _decorate(dict(data), stamp, ttl)


def _stale(cache: dict[str, Any], day: str, ttl: int) -> dict[str, Any] | None:
    """同一天的旧快照: 上游抖动/正在重算时先用旧值顶上, 不把请求线程压在锁上。"""
    with _guard:
        if cache["date"] == day and cache["data"] is not None:
            return _decorate(dict(cache["data"]), float(cache["stamp"]), ttl)
    return None


def _computing(day: str) -> dict[str, Any]:
    """没有得到锁也没有旧快照: 返回不落缓存的占位, 让前端下一轮轮询重试。"""
    return _decorate(
        {
            "live": False,
            "pending": True,
            "reason": "预演计算中",
            "signal_date": day,
            "last_day": None,
            **_now_meta(),
        },
        time.time(),
        1,
    )


def _compute(conn: sqlite3.Connection, day: str, force: bool = False) -> dict[str, Any]:
    """预演入口: 冷缓存单飞, 并发请求最多只有一个线程做全市场计算。"""
    if not force:
        hit = _cached(_compute_cache, day, _ttl())
        if hit is not None:
            return hit
    if not _compute_lock.acquire(blocking=False):
        if not force:
            stale = _stale(_compute_cache, day, _ttl())
            if stale is not None:
                return stale
        if not _compute_lock.acquire(timeout=HTTP_TIMEOUT):
            return _computing(day)
    try:
        if not force:
            hit = _cached(_compute_cache, day, _ttl())
            if hit is not None:
                return hit
        return _compute_impl(conn, day)
    finally:
        _compute_lock.release()


def _compute_impl(conn: sqlite3.Connection, day: str) -> dict[str, Any]:
    """完整预演计算(拉行情→拼bar→特征→评分→目标持仓), 结果多级缓存共享。"""
    calendar = features.trading_days(conn)
    if day not in calendar:
        prior = [d for d in calendar if d < day]
        return _store(
            _compute_cache,
            day,
            {
                "live": False,
                "reason": "今日非交易日",
                "signal_date": day,
                "last_day": prior[-1] if prior else None,
                **_now_meta(),
            },
            _ttl(),
        )
    ctx = context.load_context(conn, day, calendar)
    if ctx is None:
        return _store(
            _compute_cache,
            day,
            {"live": False, "reason": "无历史交易日", "signal_date": day, "last_day": None, **_now_meta()},
            _ttl(),
        )

    held_codes, held = context.held_positions(conn, ctx["last_day"])
    t0 = time.time()
    quote_codes = list(ctx["daily_all"])
    quotes = realtime.fetch_quotes(quote_codes)
    quotes_sec = time.time() - t0
    missing_held = [code for code in held_codes if code not in quotes]
    coverage = len(quotes) / len(quote_codes) if quote_codes else 1.0
    if missing_held or coverage < LIVE_QUOTE_MIN_COVERAGE:
        # 残缺行情会把“没报价”误判成“该卖出”，也会让候选池凭空缩小；
        # 有上一份完整快照就沿用，没有就短缓存等待行情回填，不拿残缺池出目标。
        stale = _stale(_compute_cache, day, _ttl())
        if stale is not None and stale.get("live"):
            return stale
        return _store(
            _compute_cache,
            day,
            {
                "live": False,
                "incomplete": True,
                "reason": f"实时行情不完整（{len(quotes)}/{len(quote_codes)}），等待回填",
                "signal_date": day,
                "last_day": ctx["last_day"],
                **_now_meta(),
            },
            LIVE_INCOMPLETE_TTL_SEC,
        )
    live_bars: dict[str, dict[str, Any]] = {}
    as_of: str | None = None
    for code, quote in quotes.items():
        if ctx["daily_dates"].get(code) and ctx["daily_dates"][code][-1] >= day:
            continue  # 库里已有今日K线, 交给正式记录
        bar = context.quote_bar(quote, day)
        if bar is None:
            continue
        bar = context.fill_auction_volume(bar, ctx["daily_all"].get(code) or [])
        live_bars[code] = bar
        stamp = str(quote.get("time") or "")
        if stamp and (as_of is None or stamp > as_of):
            as_of = stamp
    if not live_bars:
        return _store(
            _compute_cache,
            day,
            {
                "live": False,
                "reason": "实时行情尚未覆盖今日",
                "signal_date": day,
                "as_of": as_of,
                "last_day": ctx["last_day"],
                **_now_meta(),
            },
            _ttl(),
        )

    t1 = time.time()
    daily_all = {c: list(b) for c, b in ctx["daily_all"].items()}
    daily_dates = {c: list(d) for c, d in ctx["daily_dates"].items()}
    for code, bar in live_bars.items():
        daily_all[code].append(bar)
        daily_dates[code].append(day)
    provider = macd_states.MacdStateProvider.from_bars(daily_all)

    bench_map = {b["date"]: b["close"] for b in ctx["bench"]}
    rows = features.build_features(day, ctx["meta"], daily_all, ctx["shares_all"], bench_map)
    features.attach_macd(rows, day, provider)
    candidates = features.select_core_candidates(rows)
    cross_section.enrich(candidates, ctx["bench"])
    features.score(candidates)
    last_decision = core_decisions.decision_at(conn, ctx["last_day"])
    # v7: core 与防御独立，防御排名不再影响 core 候选/目标。
    shares = slices.slice_shares(ctx["shares_all"], ctx["shares_dates"], day)
    scored = core.score_rows(candidates, daily_all, shares, provider, day)
    for rank, row in enumerate(scored, 1):
        row["core_rank"] = rank
    scoring_sec = time.time() - t1

    on_rebalance = rebalance.should_rebalance(calendar, day)
    ranked = [r["code"] for r in scored]
    rebalance_day = bool(on_rebalance or not held_codes)
    target = rebalance.rebalance(held_codes, ranked) if rebalance_day else list(held_codes)
    data = {
        "live": True,
        "signal_date": day,
        "last_day": ctx["last_day"],
        "as_of": as_of,
        "meta": ctx["meta"],
        "daily_all": daily_all,
        "rows": rows,
        "candidates": candidates,
        "scored": scored,
        "held_codes": held_codes,
        "held": held,
        "target": target,
        "on_rebalance": rebalance_day,
        "defense_excluded": [],
        "defense_trigger": False,
        "next_rebalance": rebalance.next_rebalance(calendar, day),
        "last_node": last_decision["date"] if last_decision else None,
        "quotes": quotes,
        "live_bars": live_bars,
        "timing": {"quotes_sec": round(quotes_sec, 3), "scoring_sec": round(scoring_sec, 3)},
    }
    return _store(_compute_cache, day, data, _ttl())


def _pick(bucket: str, rank: int, row: dict[str, Any], text: str, reason: dict[str, Any]) -> dict[str, Any]:
    return {
        "bucket": bucket,
        "rank": rank,
        "pick_rank": rank,
        "code": row["code"],
        "name": row["name"],
        "theme": row["theme"],
        "fund_type": row["fund_type"],
        "baseline_score": row["baseline_score"],
        "reason_text": text,
        "reason": reason,
        "next_return": None,
    }


def _core_picks(scored: list[dict[str, Any]], target: list[str]) -> list[dict[str, Any]]:
    by_code = {r["code"]: r for r in scored}
    picks = []
    for code in target:
        row = by_code.get(code)
        if row is None:
            continue
        picks.append(
            _pick(
                "core",
                row["core_rank"],
                row,
                attack_reason.reason_text(row, row["core_rank"], True),
                attack_reason.reason_json(row, row["core_rank"], True),
            )
        )
    return picks


def _core_actions(
    held: list[dict[str, Any]], target: list[str], scored: list[dict[str, Any]]
) -> dict[str, list[dict[str, Any]]]:
    """把当前持仓与目标持仓拆成持有/卖出/买入，页面不再自己算调仓差。"""
    weight = round(1 / len(target), 6) if target else None
    by_code = {str(row["code"]): row for row in scored}
    held_codes = {str(row["code"]) for row in held}
    target_codes = {str(code) for code in target}
    hold = [
        {
            "code": str(row["code"]),
            "name": row.get("name"),
            "weight": weight,
            "core_rank": row.get("core_rank"),
        }
        for row in held
        if str(row["code"]) in target_codes
    ]
    sell = [
        {
            "code": str(row["code"]),
            "name": row.get("name"),
            "core_rank": row.get("core_rank"),
            "today_rank": row.get("today_rank"),
        }
        for row in held
        if str(row["code"]) not in target_codes
    ]
    buy = []
    for code in target:
        key = str(code)
        if key in held_codes:
            continue
        row = by_code.get(key)
        if row is None:
            continue
        buy.append(
            {
                "code": key,
                "name": row.get("name"),
                "weight": weight,
                "core_rank": row.get("core_rank"),
                "core_score": row.get("core_score"),
            }
        )
    return {"hold": hold, "sell": sell, "buy": buy}


def _held_with_rank(c: dict[str, Any]) -> list[dict[str, Any]]:
    """当前持仓补上今日排名; 缺排名=已跌出评分池, 与全量排名的今日列同源。"""
    today_rank = {r["code"]: r["core_rank"] for r in c["scored"]}
    return [{**h, "today_rank": today_rank.get(h["code"])} for h in c["held"]]


def _live_actions(c: dict[str, Any], day: str, held: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """下一节点的持有/买入/卖出预估; 盘中预演与全量排名共用同一份计算快照。"""
    held = held if held is not None else _held_with_rank(c)
    if c.get("defense_trigger"):
        mode, note = "defense_trigger", "防御触发：今日收盘换出防御候选池内的持仓（盘中预估）"
    elif c["on_rebalance"]:
        mode, note = "rebalance", "盘中预估，收盘确认"
    else:
        mode, note = "hold", "今日非换仓日，持有不变"
    return {
        "mode": mode,
        "note": note,
        "signal_date": day,
        "last_node": c["last_node"],
        "as_of": c.get("as_of"),
        **_core_actions(held, c["target"], c["scored"]),
    }


def build_picks(conn: sqlite3.Connection, day: str, force: bool = False) -> dict[str, Any]:
    """轻量预演响应: 目标持仓 + 当前持仓 + 元信息; 给今日页上部双卡。"""
    if not force:
        hit = _cached(_picks_cache, day, _ttl())
        if hit is not None:
            return hit
    c = _compute(conn, day, force=force)
    if c.get("pending"):
        return c  # 占位不落缓存, 避免把正常快照覆盖成“计算中”
    if c.get("incomplete"):
        return c  # 行情残缺只由 _compute_cache 短缓存, 不占满 picks 的 60 秒
    if not c.get("live"):
        return _store(_picks_cache, day, c, _ttl())
    baseline_sorted = sorted(c["candidates"], key=lambda r: -r["baseline_score"])
    top_rows = c["scored"][:TODAY_TOP_N]
    top_closes = context.node_closes(conn, c["last_node"], [r["code"] for r in top_rows])
    held = _held_with_rank(c)
    actions = _live_actions(c, day, held)
    payload = {
        "live": True,
        "signal_date": day,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "rule_version": LIVE_RULE_VERSION,
        "codes_with_bar": len(c["live_bars"]),
        "codes_with_enough_history": len(c["rows"]),
        "scored": len(c["candidates"]),
        "min_aum_yi": features.DEFAULT_MIN_AUM_YI,
        "shares_available": sum(r["shares_yi"] is not None for r in c["rows"]),
        "evaluation": {"skipped": "盘中预演不结算"},
        "rebalance": c["on_rebalance"],
        "defense_trigger": bool(c.get("defense_trigger")),
        "defense_excluded": c.get("defense_excluded") or [],
        "next_rebalance": c["next_rebalance"],
        "last_node": c["last_node"],
        "picks": {
            "core": _core_picks(c["scored"], c["target"]),
            "baseline_codes": [r["code"] for r in baseline_sorted[:BASELINE_TOP]],
        },
        "today_top": [
            {
                "rank": r["core_rank"],
                "code": r["code"],
                "name": r["name"],
                "score": r["core_score"],
                "node_close": top_closes.get(r["code"]),
            }
            for r in top_rows
        ],
        "hold_top": core.HOLD_TOP,
        "buffer_rank": core.HOLD_BUFFER_RANK,
        "held": held,
        "actions": actions,
        "as_of": c["as_of"],
        "is_trading": realtime.is_trading_time(),
        "last_day": c["last_day"],
        "server_now": int(time.time()),
        "timing": c["timing"],
    }
    return _store(_picks_cache, day, payload, _ttl())


def _attach_node_marks(conn: sqlite3.Connection, built: list[dict[str, Any]], node: str | None) -> None:
    """给全量实时排名补最近节点的收盘价与排名，供「节点涨跌 / 排名变化」使用。"""
    if not node:
        return
    closes = context.node_closes(conn, node, [str(row["code"]) for row in built])
    ranks: dict[str, int] = {}
    # 节点全量排名优先读筛选快照；快照存在时 build_cached 命中很快。
    # 只有快照缺失/损坏时才退回 fitted_core_pick 的 top20+持仓（部分行会是 —）。
    try:
        from pages.strategy.today.screen import cache as screen_cache
        from pages.strategy.today.screen import store as screen_store

        screen_store.ensure_schema(conn)
        if screen_store.get(conn, node) is not None:
            screen = screen_cache.build_cached(conn, node)
            ranks = {
                str(row["code"]): int(row["attack_rank"])
                for row in screen.get("rows", [])
                if row.get("attack_rank") is not None
            }
    except Exception:  # noqa: BLE001 - 快照只影响展示，失败退回节点 pick
        ranks = {}
    if not ranks:
        ranks = {
            str(row["code"]): int(row["core_rank"])
            for row in conn.execute(
                "SELECT code, core_rank FROM fitted_core_pick WHERE signal_date=?",
                (node,),
            )
            if row["core_rank"] is not None
        }
    for row in built:
        code = str(row["code"])
        row["node_close"] = closes.get(code)
        row["node_rank"] = ranks.get(code)


def build_ranking(conn: sqlite3.Connection, day: str, force: bool = False) -> dict[str, Any]:
    """全量实时排名(约 3MB): 10 分钟一批; 与收盘筛选同构, 前端复用同一表格组件。"""
    if not force:
        hit = _cached(_ranking_cache, day, RANKING_TTL_SEC)
        if hit is not None:
            return hit
    c = _compute(conn, day, force=force)
    if c.get("pending"):
        return c  # 占位不落缓存, 避免把正常快照覆盖成“计算中”
    if c.get("incomplete"):
        return c  # 行情残缺只由 _compute_cache 短缓存, 不占满 ranking 的 10 分钟
    if not c.get("live"):
        return _store(_ranking_cache, day, c, RANKING_TTL_SEC)
    built = rows.build_rows(
        c["meta"], c["daily_all"], c["rows"], c["candidates"], c["scored"], set(c["held_codes"]), c["quotes"], day
    )
    # 全量排名也要带节点基准：前端「节点涨跌 / 排名变化」对所有标的都可用，
    # 不只对当前持仓可用（未持有 = 若节点买入至今）。
    _attach_node_marks(conn, built, c["last_node"])
    held = _held_with_rank(c)
    payload = {
        "live": True,
        "signal_date": day,
        "as_of": c["as_of"],
        "scored": len(c["candidates"]),
        "server_now": int(time.time()),
        "excluded": c.get("defense_excluded") or [],
        "rows": built,
        # 下面这些必须和 rows 来自同一个 c: 前端用它渲染持仓 chips / 下一节点预览,
        # 不能再拿另一条 60 秒预演的动作去拼，否则两个定时周期会互相打架。
        "held": held,
        "target": c["target"],
        "actions": _live_actions(c, day, held),
        "rebalance": c["on_rebalance"],
        "defense_trigger": bool(c.get("defense_trigger")),
        "next_rebalance": c["next_rebalance"],
        "last_node": c["last_node"],
        "hold_top": core.HOLD_TOP,
        "buffer_rank": core.HOLD_BUFFER_RANK,
    }
    return _store(_ranking_cache, day, payload, RANKING_TTL_SEC)


def refresh(
    conn: sqlite3.Connection,
    day: str | None = None,
    on_phase: Any = None,
) -> dict[str, Any]:
    """手动全量拉取: 清行情缓存与全部预演缓存, 立即重建 picks 与排名, 返回实测耗时。"""
    d = day or datetime.now().strftime("%Y-%m-%d")
    realtime.clear_cache()
    with _guard:
        for cache in (_compute_cache, _picks_cache, _ranking_cache):
            cache.update(date=None, stamp=0.0, data=None)
    if on_phase:
        on_phase(0, "picks")
    picks = build_picks(conn, d, force=True)
    if on_phase:
        on_phase(1, "ranking")
    ranking = build_ranking(conn, d, force=True)
    return {
        "refreshed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "picks": picks,
        "ranking_rows": len(ranking.get("rows") or []),
    }


_REFRESH_LOCK = threading.Lock()
REFRESH_PHASES = ("picks", "ranking")
_REFRESH_STATE: dict[str, Any] = {
    "state": "idle",
    "phase": "idle",
    "phase_index": 0,
    "phase_total": len(REFRESH_PHASES),
    "started_at": None,
    "started_at_ms": None,
    "finished_at": None,
    "finished_at_ms": None,
    "refreshed_at": None,
    "ranking_rows": 0,
    "error": None,
}


def _refresh_snapshot_locked() -> dict[str, Any]:
    now = time.time()
    state = dict(_REFRESH_STATE)
    state["server_now_ms"] = int(now * 1000)
    started = state.get("started_at_ms")
    end = state.get("finished_at_ms") or state["server_now_ms"]
    state["elapsed_ms"] = max(0, end - started) if started else None
    return state


def refresh_status() -> dict[str, Any]:
    with _REFRESH_LOCK:
        return _refresh_snapshot_locked()


def _refresh_worker() -> None:
    from domains.shared.db import get_conn

    conn = get_conn()

    def phase(index: int, name: str) -> None:
        with _REFRESH_LOCK:
            _REFRESH_STATE.update(phase=name, phase_index=index + 1)

    try:
        result = refresh(conn, on_phase=phase)
    except Exception as e:  # noqa: BLE001 - 后台刷新失败写状态，不杀线程
        with _REFRESH_LOCK:
            _REFRESH_STATE.update(
                state="failed",
                phase="failed",
                finished_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                finished_at_ms=int(time.time() * 1000),
                error=str(e),
            )
        return
    with _REFRESH_LOCK:
        _REFRESH_STATE.update(
            state="done",
            phase="done",
            phase_index=len(REFRESH_PHASES),
            finished_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            finished_at_ms=int(time.time() * 1000),
            refreshed_at=result.get("refreshed_at"),
            ranking_rows=int(result.get("ranking_rows") or 0),
            error=None,
        )


def refresh_async() -> dict[str, Any]:
    """Kick a background full refresh and return immediately; status is polled."""
    with _REFRESH_LOCK:
        if _REFRESH_STATE["state"] == "running":
            return _refresh_snapshot_locked()
        _REFRESH_STATE.update(
            state="running",
            phase="starting",
            phase_index=0,
            started_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            started_at_ms=int(time.time() * 1000),
            finished_at=None,
            finished_at_ms=None,
            refreshed_at=None,
            ranking_rows=0,
            error=None,
        )
        threading.Thread(target=_refresh_worker, name="live-refresh", daemon=True).start()
        return _refresh_snapshot_locked()
