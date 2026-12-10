"""数据时钟：上一交易日收盘后到下一交易日 09:30 前的展示窗口。"""

from __future__ import annotations

from datetime import datetime

from domains.shared import clock as data_clock
from domains.shared.db import get_conn


def _seed() -> None:
    conn = get_conn()
    with conn:
        conn.executemany(
            "INSERT INTO trade_calendar (date) VALUES (?)",
            [("2026-12-10",), ("2026-12-11",), ("2026-12-14",)],
        )
        conn.execute("INSERT INTO etf_daily (date, code, close) VALUES ('2026-12-10', '510300', 1.0)")
        conn.execute(
            "INSERT INTO strategy_state_daily "
            "(strategy_id, date, state, reason, decision_date, node_date) "
            "VALUES ('core', '2026-12-10', 'normal', 'test', '2026-12-03', '2026-12-03')"
        )


def _at(day: str, hour: int, minute: int) -> datetime:
    return datetime.strptime(f"{day} {hour:02d}:{minute:02d}", "%Y-%m-%d %H:%M").replace(
        tzinfo=data_clock.SHANGHAI_TZ
    )


def test_preopen_window_keeps_previous_session_until_0930() -> None:
    _seed()
    conn = get_conn()

    morning = data_clock.resolve(conn, today="2026-12-11", now=_at("2026-12-11", 9, 0))
    assert morning.as_of == "2026-12-10"
    assert morning.live is True
    assert morning.preopen is True

    open_ = data_clock.resolve(conn, today="2026-12-11", now=_at("2026-12-11", 9, 30))
    assert open_.preopen is False

    # 周五收盘结算后，周末到周一 09:30 前继续展示周五的持仓/收益。
    with conn:
        conn.execute("UPDATE strategy_state_daily SET date='2026-12-11'")
    weekend = data_clock.resolve(conn, today="2026-12-12", now=_at("2026-12-12", 10, 0))
    assert weekend.as_of == "2026-12-11"
    assert weekend.preopen is True

    monday = data_clock.resolve(conn, today="2026-12-14", now=_at("2026-12-14", 9, 0))
    assert monday.preopen is True
