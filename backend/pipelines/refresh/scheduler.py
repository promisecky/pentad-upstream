"""收盘自动刷新链的调度器: 槽位时刻、失败重试与运行时状态。

手动按钮仍是权威入口, 这里只回答"什么时刻跑哪条链"; 链的具体步骤(均幂等)在
pipelines/refresh/chain.py 里:
- 18:30 主链: 日K增量 → 指数补抓 → 份额补缺 → 进攻策略节点 → 日度记录。
- 22:30 补一趟, 主要等中证指数当晚发布。
- 次日 00:20 份额链: 交易所份额 T+1 发布(00:00 之后), 强制重拉最近 4 个交易日,
  刷新原始层并重算最近交易日的日度记录。正式 core 节点在 T-1 份额上已经决策完成,
  00:20 链不会用 T 日份额改写节点目标; 只为旧库/异常节点保留补算兜底。

任何一步失败都不推进"今晚已完成"标记, 冷却 30 分钟后重试; 重试 3 次仍失败则
放弃当晚(下一槽位的链会自然补上)。网抓全程受 kline 请求级节流, 主链约 10 分钟。
"""

from __future__ import annotations

import multiprocessing
import threading
import time
from datetime import datetime, timedelta
from datetime import time as clock
from queue import Empty
from typing import Any, Callable

from pipelines.refresh import chain as refresh_chain

# 00:20 份额回补(T+1 数据 00:00 后才发布); 18:30 收盘主链; 22:30 等中证指数。
RUN_SLOTS = (("shares", (0, 20)), ("close", (18, 30)), ("late", (22, 30)))
CHECK_INTERVAL_SEC = 60
RETRY_COOLDOWN_SEC = 30 * 60
MAX_ATTEMPTS_PER_SLOT = 3
# 进程重启后不要补跑已经过去很久的槽位：15:57 再跑 00:20 份额链会造成一次
# 半小时的全量重建，页面在重建窗口里只剩部分策略。超过 6 小时的槽位直接
# 记完成，后续收盘链的增量抓取会补上缺失数据。
MAX_CATCHUP_AGE = timedelta(hours=6)
# 上一个交易日节点缺失时，白天/启动时补算；10 分钟内只尝试一次，避免链失败时刷屏。
NODE_CATCHUP_COOLDOWN_SEC = 10 * 60
# 子进程必须在这段时间内完成模块导入并报到，否则回退到进程内执行。
CHAIN_STARTUP_TIMEOUT_SEC = 60


class ChainStartupError(RuntimeError):
    """刷新链子进程未完成启动（导入失败/超时），调用方应回退进程内执行。"""


_CATCHUP_UNTIL = 0.0

# 定时任务页的静态说明：调度时刻/执行逻辑/影响数据以这里为唯一事实源。
# 运行时状态(下次执行、当前阶段、上次完成)由 status() 与页面适配器补齐。
SCHEDULE_SPECS: tuple[dict[str, Any], ...] = (
    {
        "id": "tick",
        "group": "minute",
        "name": "调度器心跳",
        "schedule": "每 60 秒",
        "short_schedule": "每 60 秒",
        "schedule_note": "常驻线程；不是整分触发，启动后每 60 秒检查一次",
        "scheduled": True,
        "purpose": "检查是否到达刷新槽位，处理重试冷却、周末跳过与一键准备让路。",
        "affects": ["调度器状态", "槽位完成标记", "重试冷却", "下次执行时间"],
        "steps": [
            "读取当前时间，计算并写入下一次自动任务时间。",
            "若「一键准备」正在运行，本轮直接跳过，避免两套全量抓取并发。",
            "按 00:20 → 18:30 → 22:30 顺序寻找今天尚未成功的槽位。",
            "周末跳过行情链；周六只允许 00:20 份额链，周日全部跳过。",
            "槽位到期则同步执行对应刷新链；执行期间不再启动第二个槽位。",
            "失败后冷却 30 分钟，同一槽位最多重试 3 次；成功后写入当天完成标记。",
        ],
        "notes": [
            "手动「一键准备」和手动任务仍是权威入口；自动链只补缺口。",
            "进程重启后运行时完成标记清零，但所有步骤幂等，下一轮只补缺失数据。",
            "主链运行约 10 分钟，心跳线程会等待链结束再进入下一轮检查。",
        ],
    },
    {
        "id": "shares",
        "group": "daily",
        "name": "凌晨份额链",
        "schedule": "每日 00:20（周一至周六；周日跳过）",
        "short_schedule": "00:20",
        "schedule_note": "取交易所 T+1 发布的份额；周六只补周五份额",
        "scheduled": True,
        "purpose": "重拉最近 4 个交易日份额，刷新原始层并重算最近交易日记录；不按 T 日份额改写 T-1 已定的节点目标。",
        "affects": [
            "L1 etfs（新增标的/退市标记）",
            "L1 etf_shares（份额）",
            "L1 etf_adjust_event / etf_adjust_state（复权事件抽查）",
            "L3 fitted_core_pick（节点补算）",
            "L2 fitted_daily_summary（日度记录）",
            "L2 fact_macro_daily（宏观）",
            "L3 strategy_*（策略实体）",
            "L3 strategy_*_daily（日度账本）",
            "筛选快照缓存",
        ],
        "steps": [
            "检查 ETF 清单与日K是否存在；空库直接跳过并提示先执行一键准备。",
            "刷新交易日历，刷新 ETF 清单：新增标的入库，连续缺席超过宽限期的标的标记退市。",
            "重拉最近 4 个交易日份额（SHARES_RESYNC_DAYS=4），已覆盖日期自动跳过。",
            "抽查最近 7 天未审计标的的 qfq 重叠窗口；发现分红/折算时可信基准增量套用，否则排队等全量修复。",
            "节点目标已在 T-1 份额上最终确定；仅在旧库节点未完成时兜底补算。",
            "重算最近交易日日度记录：有缺口从缺口前一日开始，否则兜底重算最后 2 日。",
            "预热最新筛选快照，避免页面首次打开时冷算。",
            "同步 L2 宏观、L3 策略实体与日度账本，保证今日/交易记录/策略对比同源。",
        ],
        "notes": [
            "份额在 T+1 凌晨 00:00 后才发布，节点日 T 的份额要到 T+1 才完整。",
            "周六 00:20 只为周五份额跑一次；周日不跑。",
            "所有抓取和重算均幂等，重复执行只补缺口。",
        ],
    },
    {
        "id": "close",
        "group": "daily",
        "name": "收盘主链",
        "schedule": "交易日 18:30",
        "short_schedule": "18:30",
        "schedule_note": "非交易日由交易日历排除；主链约 10 分钟",
        "scheduled": True,
        "purpose": "收盘后补日K/指数/份额，重算换仓节点与日度记录，并刷新策略读模型。",
        "affects": [
            "L1 trade_calendar（交易日历）",
            "L1 etfs（新增标的/退市标记）",
            "L1 etf_daily（日K终值 + 复权重叠审计）",
            "L1 etf_adjust_event / etf_adjust_state（分红/折算）",
            "L1 index_daily（指数）",
            "L1 etf_shares（份额）",
            "L3 fitted_core_pick（换仓节点）",
            "L2 fitted_daily_summary（日度记录）",
            "L2 fact_macro_daily（宏观）",
            "L3 strategy_*（策略实体）",
            "L3 strategy_*_daily（日度账本）",
            "筛选快照缓存",
        ],
        "steps": [
            "检查 ETF 清单、交易日历与当天是否为交易日；不满足则跳过。",
            "刷新 ETF 清单：新增标的入库，连续缺席超过宽限期的标的标记退市；新标的后补历史日K。",
            "增量抓取全部在册标的日K；16:15 后重拉当天终值，覆盖盘中快照。",
            "增量抓取指数日线，中证官方数据晚于收盘时下一趟继续补。",
            "补齐缺失份额；当天份额通常尚未发布，缺失属正常。",
            "若最新换仓节点未落库，重建节点；若当天就是节点且已过 16:15，按收盘终值重算。",
            "节点目标已由 T-1 份额确定；T 日份额落地不再改写目标，仅用于刷新数据与记录。",
            "日K增量带 20 个交易日重叠窗口，发现分红/折算时写入并套用复权事件；基准不可信则排队等全量修复。",
            "重算日度记录：有缺口从缺口前一日开始，否则兜底重算最后 2 日。",
            "预热最新筛选快照，并同步 L2 宏观、L3 策略实体与日度账本。",
        ],
        "notes": [
            "16:15 前写入的当天 K 线只是盘中快照，收盘链必须让最后一次落库取到收盘价。",
            "当天不是交易日、日历未更新或清单为空时，链会提前结束。",
            "失败不推进当晚完成标记，冷却 30 分钟后重试，最多 3 次。",
        ],
    },
    {
        "id": "late",
        "group": "daily",
        "name": "晚间补抓链",
        "schedule": "交易日 22:30",
        "short_schedule": "22:30",
        "schedule_note": "等中证指数当晚发布后再补一趟",
        "scheduled": True,
        "purpose": "执行与收盘主链相同的增量逻辑，补齐晚发布的指数/份额并再次结算。",
        "affects": [
            "L1 etf_daily（日K终值 + 复权重叠审计）",
            "L1 etf_adjust_event / etf_adjust_state（分红/折算）",
            "L1 index_daily（指数）",
            "L1 etf_shares（份额）",
            "L3 fitted_core_pick（换仓节点）",
            "L2 fitted_daily_summary（日度记录）",
            "L2 fact_macro_daily（宏观）",
            "L3 strategy_*（策略实体）",
            "L3 strategy_*_daily（日度账本）",
            "筛选快照缓存",
        ],
        "steps": [
            "复用收盘主链 close_chain，不维护第二套执行逻辑。",
            "检查交易日与清单；非交易日或空库直接跳过。",
            "补当天日K终值、指数日线和缺失份额。",
            "按需重算换仓节点、日度记录、筛选快照与策略读模型。",
            "若中证指数仍未发布，保留缺口，等待次日 00:20 份额链和下一晚主链继续补。",
        ],
        "notes": [
            "22:30 仍可能拿不到中证指数；这不是失败，后续槽位会继续兜底。",
            "没有新数据时只做增量检查，不重复写相同行。",
            "与 18:30 主链共用同一套幂等步骤和失败重试机制。",
        ],
    },
    {
        "id": "core_cycle",
        "group": "weekly",
        "name": "策略换仓节点",
        "schedule": "每 5 个交易日（不固定周几）",
        "short_schedule": "每 5 个交易日",
        "schedule_note": "不是独立定时器；由收盘链/份额链按交易日历检测",
        "scheduled": False,
        "purpose": "核心策略的换仓节奏：每 5 个交易日重排 top5，已持有排名 ≤15 可继续持有。",
        "affects": [
            "L3 fitted_core_pick（换仓节点）",
            "L3 fitted_daily_pick（每日 core 排名）",
            "L3 strategy_ranking / state / holding / trade / event / nav",
            "L3 strategy_*_daily（日度账本）",
            "今日 / 交易记录 / 策略对比",
        ],
        "steps": [
            "以 2015-01-05 为锚点，按交易日历每 5 个交易日生成一个换仓节点。",
            "18:30 收盘链发现最新节点未落库时，重建节点并写入 top5 与缓冲带结果。",
            "若当天正是节点且已过 16:15，按收盘价重算节点，覆盖盘中快照。",
            "节点在 T-1 份额上已完成决策；次日 00:20 份额链不再按 T 日份额重算目标。",
            "同步 L3 策略实体与日度账本，今日/交易记录/策略对比使用同一份持仓。",
        ],
        "notes": [
            "每 5 个交易日不等于固定周几；遇到节假日会顺延。",
            "锚点从 2015-01-05 起算；当前节点多落在周四，不能按周五预设。",
            "节点不是承诺持有到下一节点：周中防御触发会截断当前段并另起新段。",
            "缓冲带规则：已持有排名 ≤15 继续持有，否则下一节点调出。",
        ],
    },
)


def specs() -> list[dict[str, Any]]:
    """定时任务页的静态定义；运行时状态由 status() 与页面适配器补齐。"""
    return [dict(item) for item in SCHEDULE_SPECS]

_STATE_LOCK = threading.Lock()
_CHAIN_LOCK = threading.Lock()
_CHILD_LOCK = threading.Lock()
_CHILD: multiprocessing.process.BaseProcess | None = None
_STOP = threading.Event()
_STARTED = False
_DONE: dict[str, str] = {}
_ATTEMPTS: dict[str, int] = {}
_COOLDOWN_UNTIL: dict[str, float] = {}
_STATE: dict[str, Any] = {
    "state": "idle",
    "slot": None,
    "stage": None,
    "signal_date": None,
    "started_at": None,
    "finished_at": None,
    "detail": None,
    "next_run": None,
    "last_tick_at": None,
}


def _set(**fields: Any) -> None:
    with _STATE_LOCK:
        _STATE.update(fields)


def status() -> dict[str, Any]:
    with _STATE_LOCK:
        data = dict(_STATE)
        data["done"] = dict(_DONE)
    return data


def _stamp(now: datetime) -> str:
    return now.strftime("%Y-%m-%d %H:%M:%S")


def _report(stage: str | None, detail: str | None = None) -> None:
    """刷新链的运行阶段回调: 每步开始/结束时更新对外状态。"""
    _set(stage=stage, detail=detail)


def _chain_worker(slot: str, messages: Any) -> None:
    """刷新链子进程入口: 独立解释器与 GIL, 通过队列把阶段和结果回传父进程。"""
    messages.put(("ready",))

    def report(stage: str | None, detail: str | None = None) -> None:
        messages.put(("stage", stage, detail))

    try:
        result = refresh_chain.shares_chain(report) if slot == "shares" else refresh_chain.close_chain(report)
        messages.put(("result", result))
    except Exception as exc:  # noqa: BLE001 - 子进程边界必须把异常带回父进程
        import traceback

        messages.put(("error", str(exc), traceback.format_exc()))
    finally:
        messages.put(("end",))
        messages.close()
        messages.join_thread()


def _await_chain(proc: Any, messages: Any) -> dict[str, Any]:
    """等待子进程结束并转发阶段状态; 链异常在父进程重新抛出, 由重试机制兜底。"""
    global _CHILD
    result: dict[str, Any] | None = None
    error: str | None = None
    error_tb: str | None = None
    ready = False
    started = time.monotonic()
    try:
        while True:
            if _STOP.is_set():
                proc.terminate()
                raise RuntimeError("调度器已停止, 刷新链子进程被终止")
            try:
                kind, *payload = messages.get(timeout=0.5)
            except (Empty, EOFError):
                if not proc.is_alive():
                    break
                if not ready and time.monotonic() - started > CHAIN_STARTUP_TIMEOUT_SEC:
                    proc.terminate()
                    raise ChainStartupError("刷新链子进程启动超时") from None
                continue
            if kind == "ready":
                ready = True
            elif kind == "stage":
                _report(payload[0], payload[1])
            elif kind == "result":
                result = payload[0]
            elif kind == "error":
                error, error_tb = payload[0], payload[1]
            elif kind == "end":
                break
    finally:
        proc.join(timeout=5)
        if proc.is_alive():
            proc.terminate()
            proc.join(timeout=5)
        with _CHILD_LOCK:
            _CHILD = None
        messages.close()
    if error:
        print(error_tb, flush=True)
        raise RuntimeError(error)
    if result is None:
        if not ready:
            raise ChainStartupError(f"刷新链子进程启动失败 (exitcode={proc.exitcode})")
        raise RuntimeError(f"刷新链子进程异常退出 (exitcode={proc.exitcode})")
    return result


def _chain_subprocess(slot: str, worker: Callable[[str, Any], None] = _chain_worker) -> dict[str, Any]:
    """在独立进程跑刷新链: API 不再和 pandas/账本重建争同一个 GIL。"""
    global _CHILD
    ctx = multiprocessing.get_context("spawn")
    messages = ctx.Queue()
    proc = ctx.Process(target=worker, args=(slot, messages), daemon=True)
    proc.start()
    with _CHILD_LOCK:
        _CHILD = proc
    return _await_chain(proc, messages)


def _chain_inprocess(slot: str) -> dict[str, Any]:
    return refresh_chain.shares_chain(_report) if slot == "shares" else refresh_chain.close_chain(_report)


def _warm_api_defense_preview() -> None:
    """子进程里的 warm_async 只暖子进程; 链结束后在 API 进程再预热一次。"""
    try:
        from domains.strategy import defense

        # 链结束后数据已换了一版，先丢 API 进程里的旧篮子再预热，避免缓存键漏掉数据修订。
        defense.clear_cache()
        defense.warm_async()
    except Exception as exc:  # noqa: BLE001 - 预热失败不影响链结果, 请求会按需计算
        print(f"[SCHEDULER] 防御篮子预热失败: {exc}", flush=True)


def _chain(slot: str) -> dict[str, Any]:
    try:
        result = _chain_subprocess(slot)
    except (OSError, ImportError, NotImplementedError, ChainStartupError) as exc:
        # spawn 被环境禁用/子进程导入失败时退回原路径; 链本身失败仍照常上抛并进入冷却重试。
        print(f"[SCHEDULER] 子进程启动失败, 回退进程内执行: {exc}", flush=True)
        return _chain_inprocess(slot)
    _warm_api_defense_preview()
    return result


def run_chain(slot: str = "manual") -> dict[str, Any]:
    """同步跑对应槽位的链(供调度线程使用); 状态写入模块级 _STATE 供接口查询。"""
    now = datetime.now()
    with _CHAIN_LOCK:
        _set(
            state="running",
            slot=slot,
            stage="starting",
            started_at=_stamp(now),
            finished_at=None,
            detail=None,
        )
        try:
            result = _chain(slot)
        except Exception as e:  # noqa: BLE001 - 后台失败要落状态, 由重试机制兜底
            _set(state="failed", stage=None, detail=str(e), finished_at=_stamp(datetime.now()))
            raise
        signal_date = result.get("last_bar") or _STATE["signal_date"]
        _set(
            state="skipped" if result.get("skipped") else "done",
            stage=None,
            signal_date=signal_date,
            detail=str(result),
            finished_at=_stamp(datetime.now()),
        )
        return result


def _slot_key(today: str, slot: str) -> str:
    return f"{today}:{slot}"


def _due_slot(now: datetime) -> str | None:
    """当前时刻应执行、且今晚还没成功的槽位; 早于第一个槽位返回 None。"""
    today = now.strftime("%Y-%m-%d")
    for slot, (hour, minute) in RUN_SLOTS:
        if now.hour < hour or (now.hour == hour and now.minute < minute):
            return None
        if _DONE.get(slot) != today:
            return slot
    return None


def _next_run(now: datetime) -> str:
    for _, (hour, minute) in RUN_SLOTS:
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target > now:
            return _stamp(target)
    first = (now + timedelta(days=1)).replace(hour=RUN_SLOTS[0][1][0], minute=RUN_SLOTS[0][1][1], second=0)
    return _stamp(first)


def next_run_for(slot: str, now: datetime, calendar: list[str] | None = None) -> str | None:
    """单个槽位的下次执行时间。

    close/late 优先按交易日历跳过节假日；日历没有未来日期时退回工作日估算。
    shares 固定检查周一至周六的 00:20；tick/core_cycle 没有独立的下次执行时刻。
    """
    slot_times = dict(RUN_SLOTS)
    if slot not in slot_times:
        return None
    hour, minute = slot_times[slot]
    days = set(calendar or [])
    today = now.strftime("%Y-%m-%d")
    has_future_calendar = any(day > today for day in days)
    for offset in range(0, 15):
        target_day = (now + timedelta(days=offset)).date()
        target = datetime.combine(target_day, clock(hour, minute))
        if target <= now:
            continue
        if slot == "shares":
            if target_day.weekday() == 6:
                continue
        elif has_future_calendar:
            if target_day.isoformat() not in days:
                continue
        elif target_day.weekday() >= 5:
            continue
        return _stamp(target)
    return None


def _mark_done(slot: str, today: str) -> None:
    with _STATE_LOCK:
        _DONE[slot] = today


def _data_current(now: datetime) -> bool:
    """收盘后数据已经结算到当天时，重启不需要再跑一遍完整收盘链。"""
    from domains.shared.db import get_conn

    today = now.strftime("%Y-%m-%d")
    conn = get_conn()
    daily = conn.execute("SELECT MAX(date) FROM etf_daily").fetchone()[0]
    index = conn.execute("SELECT MAX(date) FROM index_daily WHERE code='000300'").fetchone()[0]
    records = conn.execute("SELECT MAX(signal_date) FROM fitted_daily_summary").fetchone()[0]
    state = conn.execute("SELECT MAX(date) FROM strategy_state_daily").fetchone()[0]
    return (
        str(daily)[:10] == today
        and str(index)[:10] == today
        and str(records)[:10] == today
        and str(state)[:10] == today
    )


def _manual_bootstrap_running() -> bool:
    """手动「一键准备」是空库初始化/全量补数的权威入口, 运行期间自动链让路。

    两套全量拉取并发会重复请求并放大限流风险; 让路不丢事: 准备结束后下一个 tick
    仍会发现槽位未完成, 自动链再按增量补一遍即可。
    """
    # 延迟导入: 页面域反向依赖调度器, 模块级导入容易成环
    from pipelines.startup import bootstrap

    return bool(bootstrap.status()["state"] == "running")



def _catchup_target(now: datetime, calendar: list[str]) -> str | None:
    """当前时点应该已经完成的最后一个交易日。

    18:30 收盘链之前，目标只能到前一个交易日；18:30 之后才把当天算作
    应该已完成的交易日。周末/节假日取最后一个交易日。
    """
    today = now.strftime("%Y-%m-%d")
    close_hour, close_minute = dict(RUN_SLOTS)["close"]
    if today in calendar and (now.hour, now.minute) >= (close_hour, close_minute):
        return today
    prior = [day for day in calendar if day < today]
    return prior[-1] if prior else None


def _needs_node_catchup(now: datetime) -> bool:
    """最后一个已收盘交易日缺日度记录/核心节点时返回 True。"""
    from domains.marketdata.repositories import calendar as calendar_repo
    from domains.scoring.core import rebalance
    from domains.shared.db import get_conn

    calendar = calendar_repo.all_dates()
    target = _catchup_target(now, calendar)
    if not target:
        return False
    conn = get_conn()
    summary = conn.execute("SELECT 1 FROM fitted_daily_summary WHERE signal_date=?", (target,)).fetchone()
    if summary is None:
        return True
    if target in set(rebalance.rebalance_nodes(calendar, end=target)):
        pick = conn.execute("SELECT 1 FROM fitted_core_pick WHERE signal_date=? LIMIT 1", (target,)).fetchone()
        if pick is None:
            return True
    return False


def _tick(now: datetime) -> None:
    global _CATCHUP_UNTIL
    _set(next_run=_next_run(now), last_tick_at=_stamp(now))
    if _manual_bootstrap_running():
        return
    # 进程在周四收盘后没跑/链失败时，不要在周五开盘一直显示旧持仓；
    # 白天发现上一个交易日缺记录就补一条收盘链，而不是等到下一个 18:30。
    before_close = now.weekday() >= 5 or (now.hour, now.minute) < dict(RUN_SLOTS)["close"]
    if _STARTED and now.hour >= 8 and before_close and time.time() >= _CATCHUP_UNTIL:
        try:
            if _needs_node_catchup(now):
                _CATCHUP_UNTIL = time.time() + NODE_CATCHUP_COOLDOWN_SEC
                run_chain("close")
                return
        except Exception as e:  # noqa: BLE001 - 补算失败由下一轮/晚间链继续兜底
            _CATCHUP_UNTIL = time.time() + NODE_CATCHUP_COOLDOWN_SEC
            _set(state="failed", detail=f"节点补算失败: {e}")
            return
    slot = _due_slot(now)
    if slot is None:
        return
    # 周末不抓行情; 但周五份额周六凌晨才发布, 周六的份额槽位照常跑一趟。
    if now.weekday() >= 5 and not (slot == "shares" and now.weekday() == 5):
        return
    today = now.strftime("%Y-%m-%d")
    # 手动同步/上一次链已经把当天数据结算完，重启后不要再重跑一次全量收盘链。
    if slot in ("close", "late") and refresh_chain.raw_jobs.final_bar_ready() and _data_current(now):
        _mark_done(slot, today)
        return
    slot_time = datetime.combine(now.date(), clock(*dict(RUN_SLOTS)[slot]))
    if now - slot_time > MAX_CATCHUP_AGE:
        _mark_done(slot, today)
        return
    key = _slot_key(today, slot)
    if _ATTEMPTS.get(key, 0) >= MAX_ATTEMPTS_PER_SLOT:
        _mark_done(slot, today)
        return
    if _COOLDOWN_UNTIL.get(key, 0) > time.time():
        return
    try:
        run_chain(slot)
        _mark_done(slot, today)
    except Exception:  # noqa: BLE001 - 单晚失败不终止调度线程
        _ATTEMPTS[key] = _ATTEMPTS.get(key, 0) + 1
        _COOLDOWN_UNTIL[key] = time.time() + RETRY_COOLDOWN_SEC


def _loop() -> None:
    while not _STOP.is_set():
        try:
            _tick(datetime.now())
        except Exception as e:  # noqa: BLE001 - 调度线程必须存活到下一次 tick
            _set(state="failed", detail=f"调度异常: {e}")
        _STOP.wait(CHECK_INTERVAL_SEC)


def start() -> None:
    """FastAPI 启动时调用; 重复调用只起一个线程。"""
    global _STARTED
    if _STARTED:
        return
    _STARTED = True
    threading.Thread(target=_loop, name="daily-refresh", daemon=True).start()


def stop() -> None:
    global _STARTED
    _STOP.set()
    with _CHILD_LOCK:
        child = _CHILD
    if child is not None and child.is_alive():
        child.terminate()
    _STARTED = False
