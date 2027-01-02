"""今日页聚合读模型：以两个只读 section 接口组织全部页面数据。

- `overview`：60 秒刷新节奏的实时总览，组合时间状态、调仓日历、宏观、全天候与
  纯进攻策略视图/最新正式记录/换仓情况；调仓日历字段只在这里出现一次。
- `context`：60 秒刷新节奏的策略依据上下文，组合进攻/防御排名与最近换仓区间统计
  （全天候 `segment` 与纯进攻 `pure_attack.segment` 各自独立）。

调用规范：本模块是注入式类 `TodayOverviewQueries(readers)`，`Readers` 由
`composition.build_readers()` 装配；模块内不再调用任何 finance 工厂。
两个方法都只读数据库与已物化快照，不计算 preview、不写任何表。
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime
from typing import Any

from app.application.queries import today_rebalance
from app.application.queries.readers import Readers
from app.application.queries.today import TodaySections
from app.core.db import get_conn
from app.finance.allweather_api import T_ALLWEATHER_STATE_DAILY
from app.finance.macro_api import T_FACT_MACRO_DAILY
from app.finance.rankings_api import T_RANKING_RUN
from app.finance.today_api import T_TODAY_SNAPSHOT

# 缓存失效指纹：今日页全部数据源 = 盘中快照 + 官方状态 + 排名槽位 + 宏观事实。
# 四个 MAX 均走主键/索引扫描（亚毫秒），任一写入（60s 快照或盘后结算）立即失效缓存。
_FINGERPRINT_SQL = f"""
SELECT (SELECT MAX(snapshot_at) FROM {T_TODAY_SNAPSHOT}),
       (SELECT MAX(date) FROM {T_ALLWEATHER_STATE_DAILY}),
       (SELECT MAX(signal_date) FROM {T_RANKING_RUN}),
       (SELECT MAX(signal_date) FROM {T_FACT_MACRO_DAILY})
"""


class _OverviewCache:
    """今日页聚合结果的进程内只读缓存：指纹失效 + 单飞（single-flight）。

    背景：`/api/today` 每次请求都要解压多份 zlib 快照并组装数百个盘中采样点，
    单请求很快但并发下内存/CPU 成倍放大（生产 2 核小机曾被并发打爆）。
    数据源 60 秒才变一次，N 个并发请求折叠为一次组装、其余直接复用缓存 dict。
    缓存值按只读契约返回（router 仅序列化，不得原地修改）。
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: dict[str, tuple[Any, dict[str, Any]]] = {}

    def fingerprint(self, conn: sqlite3.Connection) -> tuple:
        """当前数据源版本指纹；表缺失等异常退化为 (None,)（缓存仍按日期键失效）。"""
        try:
            row = conn.execute(_FINGERPRINT_SQL).fetchone()
        except sqlite3.Error:
            return (None,)
        return tuple(row)

    def get_or_compute(self, key: str, fp: Any, compute: Any) -> dict[str, Any]:
        with self._lock:
            hit = self._entries.get(key)
            if hit is not None and hit[0] == fp:
                return hit[1]
            value = compute()
            self._entries[key] = (fp, value)
            return value

    def clear(self) -> None:
        """测试/运维用：清空全部缓存条目。"""
        with self._lock:
            self._entries.clear()


_CACHE = _OverviewCache()


class TodayOverviewQueries:
    """今日页两个只读聚合接口（`/api/today` 与 `/api/today/context`）的入口。

    输入：composition 注入的 `Readers`；输出：wire 形状与既有接口完全一致。
    失败降级：各子 section 保持既有语义（空库占位、缺快照回退 official）。
    缓存：`now=None`（生产路径）走指纹缓存；显式传 `now`（测试/回放）永远绕过缓存。
    """

    def __init__(self, readers: Readers) -> None:
        self._readers = readers
        self._sections = TodaySections(readers)

    def warm(self) -> None:
        """后台预热：重算 overview/context 并塞入指纹缓存（best-effort）。

        由盘中快照/盘后结算任务在落库成功后调用，使后续 HTTP 请求全部纯读缓存；
        预热异常一律吞掉，不影响调用方主任务（请求路径仍可惰性组装）。
        """
        try:
            self.overview()
            self.context()
        except Exception:  # noqa: BLE001 - 预热失败不影响快照/结算主流程
            pass

    def overview(self, now: datetime | None = None) -> dict[str, Any]:
        """返回今日页实时总览（带指纹缓存；显式 `now` 绕过缓存）。"""
        if now is not None:
            return self._overview(now)
        fp = (_CACHE.fingerprint(get_conn()), datetime.now().date().isoformat())
        return _CACHE.get_or_compute("overview", fp, lambda: self._overview(datetime.now()))

    def context(self, now: datetime | None = None) -> dict[str, Any]:
        """返回策略依据上下文（带指纹缓存；显式 `now` 绕过缓存）。"""
        if now is not None:
            return self._context(now)
        fp = (_CACHE.fingerprint(get_conn()), datetime.now().date().isoformat())
        return _CACHE.get_or_compute("context", fp, lambda: self._context(datetime.now()))

    def _overview(self, now: datetime) -> dict[str, Any]:
        """返回今日页实时总览 section 聚合（只读）。

        聚合内容：`status`（时段与模式）、`calendar`（今日调仓节点与下一节点）、
        `macro`、`strategy`（仅携带 preview payload 或 official 指令）、`official`
        （最新正式记录，同时供当前持仓与策略正式回退使用）、`rebalance`（换仓情况），
        以及 `pure_attack`（纯进攻策略视图、最新正式记录与换仓情况，读取 strategy_* 表）。
        失败时由各子查询按既有降级语义返回空 section；不写数据库、不触发计算。
        """
        moment = now or datetime.now()
        today = moment.date().isoformat()
        readers = self._readers
        sections = self._sections
        calendar = sections.rebalance_calendar(today)
        return {
            "status": sections.status(now=moment),
            "calendar": calendar,
            "macro": sections.macro(now=moment),
            "strategy": sections.strategy(now=moment),
            "official": sections.official(now=moment),
            "rebalance": today_rebalance.rebalance(
                readers,
                now=moment,
                calendar_fields=calendar,
            ),
            "pure_attack": {
                "strategy": sections.pure_attack_strategy(now=moment),
                "official": sections.pure_attack_official(now=moment),
                "rebalance": today_rebalance.pure_attack_rebalance(
                    readers,
                    now=moment,
                    calendar_fields=calendar,
                ),
            },
            "pure_defense": {
                "strategy": sections.pure_defense_strategy(now=moment),
                "official": sections.pure_defense_official(now=moment),
                "rebalance": today_rebalance.pure_defense_rebalance(
                    readers,
                    now=moment,
                    calendar_fields=calendar,
                ),
            },
            "attack_cash": {
                "strategy": sections.attack_cash_strategy(now=moment),
                "official": sections.attack_cash_official(now=moment),
                "rebalance": today_rebalance.attack_cash_rebalance(
                    readers,
                    now=moment,
                    calendar_fields=calendar,
                ),
            },
        }

    def _context(self, now: datetime) -> dict[str, Any]:
        """返回策略依据上下文（只读）：排名快照，以及全天候/纯进攻各自最近区间统计。

        与实时总览同为 60 秒刷新节奏（排名快照按 60 秒同批生成，区间统计随正式数据更新），
        单独成接口以隔离大体积排名/区间数据；纯进攻区间独立放在 `pure_attack.segment`，
        不写数据库、不计算 preview。
        """
        moment = now or datetime.now()
        sections = self._sections
        return {
            "rankings": sections.rankings(now=moment),
            "segment": sections.segment(now=moment),
            "pure_attack": {
                "segment": sections.pure_attack_segment(now=moment),
            },
            "pure_defense": {
                "segment": sections.pure_defense_segment(now=moment),
            },
            "attack_cash": {
                "segment": sections.attack_cash_segment(now=moment),
            },
        }
