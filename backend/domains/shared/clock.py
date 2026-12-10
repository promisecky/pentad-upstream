"""数据时钟：裁定"官方口径截至哪一天"的唯一入口。

历史教训：as_of 曾分散在 MAX(etf_daily)、MAX(strategy_state_daily)、MAX(strategy_nav)
三处。收盘后 K 线先落库、账本 18:30 才结算，页面就会把最新 K 线日当成官方收益日，
而排名组件又用现价，同一张卡上出现两套时钟。

规则：
- 官方口径日 = 账本结算日（strategy_state_daily 最新日期）；账本为空时退回最新 K 线日。
- 只有今天是交易日、且官方口径日恰好是上一交易日时，才允许现价估算；
  账本落后超过一个交易日说明结算链异常，宁可展示旧官方数据，也不把多日涨跌标成"今日"。
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from domains.marketdata.sources import realtime
from domains.scoring import features

SHANGHAI_TZ = timezone(timedelta(hours=8))


def now_ms(now: datetime | None = None) -> int:
    """统一的服务端毫秒时钟；生产/测试都以本机本地时间解释 naive datetime。"""
    return int(time.time() * 1000) if now is None else int(now.timestamp() * 1000)


def at_ms(day: str, hour: int, minute: int) -> int:
    """某交易日 时:分（Asia/Shanghai）的 epoch 毫秒。"""
    dt = datetime.strptime(day, "%Y-%m-%d").replace(
        hour=hour, minute=minute, second=0, microsecond=0, tzinfo=SHANGHAI_TZ
    )
    return int(dt.timestamp() * 1000)


@dataclass(frozen=True)
class DataClock:
    today: str
    trading_day: bool
    trading_now: bool
    price_date: str | None  # 最新 K 线日
    settled_date: str | None  # 账本结算日
    as_of: str | None  # 官方口径/收益基准日
    live: bool  # 是否允许用当日现价覆盖收益
    preopen: bool  # 上一交易日收盘后、下一交易日 09:30 前


def _latest(conn: sqlite3.Connection, sql: str) -> str | None:
    row = conn.execute(sql).fetchone()
    value = row[0] if row else None
    return str(value)[:10] if value else None


def _is_preopen(calendar: list[str], as_of: str | None, day: str, now: datetime | None) -> bool:
    """上一交易日收盘后到下一交易日 09:30 前：页面应继续展示上一交易日的持仓/收益。"""
    if not as_of:
        return False
    nxt = next((d for d in calendar if d > as_of), None)
    if not nxt or day > nxt:
        return False
    if day < nxt:
        return True
    current = now or datetime.now(SHANGHAI_TZ)
    if current.tzinfo is None:
        current = current.replace(tzinfo=SHANGHAI_TZ)
    open_at = datetime.strptime(nxt, "%Y-%m-%d").replace(
        hour=9, minute=30, tzinfo=SHANGHAI_TZ
    )
    return current < open_at


def resolve(conn: sqlite3.Connection, today: str | None = None, now: datetime | None = None) -> DataClock:
    """读取当前数据时钟；today/now 仅测试注入，生产一律取本机日期/时间。"""
    day = today or datetime.now().strftime("%Y-%m-%d")
    calendar = features.trading_days(conn)
    trading_day = day in set(calendar)
    prior = [d for d in calendar if d < day]
    prev_trading_day = prior[-1] if prior else None
    settled = _latest(conn, "SELECT MAX(date) FROM strategy_state_daily")
    price = _latest(conn, "SELECT MAX(date) FROM etf_daily")
    as_of = settled or price
    live = bool(trading_day and as_of and as_of < day and as_of == prev_trading_day)
    return DataClock(
        today=day,
        trading_day=trading_day,
        trading_now=realtime.is_trading_time(),
        price_date=price,
        settled_date=settled,
        as_of=as_of,
        live=live,
        preopen=_is_preopen(calendar, as_of, day, now),
    )
