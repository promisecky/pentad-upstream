"""Live defense state machine: midweek trigger, lock to node, recover at node."""

from __future__ import annotations

import sqlite3
from datetime import date

from domains.scoring.core import store as core_store
from domains.shared.db import get_conn
from domains.strategy import store as strategy_store
from pipelines.build import defense_live


def _basket(conn: sqlite3.Connection, day: str) -> tuple[dict[str, float], dict]:
    return {"D": 0.4, "T": 0.6}, {"ranking": []}


def _seed(conn: sqlite3.Connection) -> None:
    from domains.facts import store as analytics_repo

    core_store.ensure_schema(conn)
    strategy_store.ensure_schema(conn)
    analytics_repo.ensure_schema(conn)
    days = [f"2024-01-{day:02d}" for day in range(2, 19)]
    # Only weekdays; Jan 2..18 2024 has weekends 6/7, 13/14.
    days = [day for day in days if date.fromisoformat(day).weekday() < 5]
    with conn:
        conn.executemany("INSERT OR REPLACE INTO trade_calendar (date) VALUES (?)", [(day,) for day in days])
        for code, base, drift in (("A", 1.0, 0.01), ("B", 1.0, 0.005), ("D", 1.0, 0.002), ("T", 1.0, 0.0005)):
            bars = [
                (day, code, base * (1 + drift) ** i, base * (1 + drift) ** i, 1_000_000)
                for i, day in enumerate(days)
            ]
            conn.executemany(
                "INSERT OR REPLACE INTO etf_daily (date, code, open, close, volume) VALUES (?, ?, ?, ?, ?)",
                bars,
            )
        conn.executemany(
            "INSERT OR REPLACE INTO fact_macro_daily "
            "(signal_date, hs300_close, hs300_ma250, hs300_below_ma250, breadth60, breadth_threshold, risk_condition) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (day, 4000.0, 3900.0, 1 if day in ("2024-01-09", "2024-01-10", "2024-01-11") else 0,
                 0.20 if day in ("2024-01-09", "2024-01-10", "2024-01-11") else 0.50, 0.30,
                 1 if day in ("2024-01-09", "2024-01-10", "2024-01-11") else 0)
                for day in days
            ],
        )
    for day, next_day in (("2024-01-02", "2024-01-09"), ("2024-01-09", "2024-01-16"), ("2024-01-16", "2024-01-23")):
        core_store.replace_node(
            conn,
            {
                "signal_date": day,
                "next_rebalance": next_day,
                "generated_at": "2024-01-01 00:00:00",
                "rule_version": "attack-v1",
                "scored": 2,
                "min_aum_yi": 2.0,
            },
            [
                {
                    "code": "A",
                    "name": "A",
                    "core_rank": 1,
                    "core_score": 1.0,
                    "held": True,
                    "action": "buy",
                    "pre_rank": 1,
                },
                {
                    "code": "B",
                    "name": "B",
                    "core_rank": 2,
                    "core_score": 0.9,
                    "held": True,
                    "action": "buy",
                    "pre_rank": 2,
                },
            ],
        )


def test_build_ending_on_node_uses_next_calendar_day_for_effective_date() -> None:
    """end 恰好是节点日时，不能因为截断日历把 effective_date 落回决策日。"""
    conn = get_conn()
    _seed(conn)

    data = defense_live.build(
        conn,
        start="2024-01-02",
        end="2024-01-16",
        basket_fn=_basket,
    )

    decisions = {row["date"]: row for row in data["decisions"]}
    assert decisions["2024-01-16"]["effective_date"] == "2024-01-17"


def test_trade_rows_mark_unchanged_targets_as_hold() -> None:
    """调仓时权重不变的持仓要写成 hold，页面才不会把它误读成清仓。"""
    conn = get_conn()
    _seed(conn)

    rows = defense_live._trade_rows(
        conn,
        {"D": 0.4, "T": 0.6},
        {"D": 0.4, "T": 0.6},
        "2024-01-10",
        "defense_node=2024-01-09",
    )

    assert {(row["code"], row["action"]) for row in rows} == {("D", "hold"), ("T", "hold")}


def test_trade_rows_only_mark_composition_changes() -> None:
    """权重微调不是买卖；只有新进/退出才标 buy/sell。"""
    conn = get_conn()
    _seed(conn)

    rows = defense_live._trade_rows(
        conn,
        {"D": 0.4, "T": 0.6},
        {"D": 0.4009, "A": 0.2, "T": 0.3991},
        "2024-01-10",
        "defense_node=2024-01-09",
    )

    assert {(row["code"], row["action"]) for row in rows} == {
        ("D", "hold"),
        ("T", "hold"),
        ("A", "buy"),
    }


def test_live_defense_midweek_trigger_locks_to_node_and_recovers() -> None:
    conn = get_conn()
    _seed(conn)

    data = defense_live.build(
        conn,
        start="2024-01-02",
        end="2024-01-18",
        basket_fn=_basket,
    )

    triggers = [e for e in data["events"] if e["event_type"] == "defense_trigger"]
    recovers = [e for e in data["events"] if e["event_type"] == "defense_recover"]
    assert [(e["event_date"], e["node_date"]) for e in triggers] == [("2024-01-09", "2024-01-09")]
    assert [(e["event_date"], e["node_date"]) for e in recovers] == [("2024-01-16", "2024-01-16")]

    states = {row["date"]: row["state"] for row in data["states"]}
    assert states["2024-01-09"] == "defense"
    assert states["2024-01-16"] == "normal"

    decisions = {row["date"]: row for row in data["decisions"]}
    assert decisions["2024-01-09"]["state"] == "defense"
    assert decisions["2024-01-09"]["target"] == {"D": 0.4, "T": 0.6}
    assert decisions["2024-01-16"]["state"] == "normal"
    assert decisions["2024-01-16"]["target"] == {"A": 0.5, "B": 0.5}

    # 决策日收盘切换：01-09 收盘后是防御，01-16 收盘后回到 core；次日生效口径由 nav/ledger 承担。
    assert {row["code"] for row in data["ledger_positions"]["2024-01-10"]} == {"D", "T"}
    assert {row["code"] for row in data["ledger_positions"]["2024-01-16"]} == {"A", "B"}
    nav = {row["date"]: row for row in data["nav"]}
    assert nav["2024-01-02"]["daily_return"] is None
    assert nav["2024-01-10"]["daily_return"] is not None
    assert nav["2024-01-16"]["daily_return"] is not None


def test_resume_build_reuses_state_before_start() -> None:
    """增量 defense 从库里的上一次状态恢复，并与全量从 start 之后的决策一致。"""
    conn = get_conn()
    _seed(conn)
    full = defense_live.build(conn, start="2024-01-02", end="2024-01-18", basket_fn=_basket)
    defense_live.rebuild(conn, start="2024-01-02", end="2024-01-18", basket_fn=_basket)
    start = "2024-01-10"

    incremental = defense_live.build(
        conn, start=start, end="2024-01-18", basket_fn=_basket, resume=True
    )

    assert incremental["start"] == start
    full_states = {row["date"]: row for row in full["states"] if row["date"] >= start}
    inc_states = {row["date"]: row for row in incremental["states"]}
    assert inc_states == full_states
    full_decisions = {row["date"]: row for row in full["decisions"] if row["date"] >= start}
    inc_decisions = {row["date"]: row for row in incremental["decisions"]}
    assert inc_decisions == full_decisions
    full_events = [row for row in full["events"] if row["event_date"] >= start]
    assert incremental["events"] == full_events


def test_missing_macro_rows_do_not_recover_defense() -> None:
    """节点日宏观事实缺失是未知，不是解除：沿用上一确认风险，保持防御。"""
    conn = get_conn()
    _seed(conn)
    with conn:
        conn.execute(
            "UPDATE fact_macro_daily SET risk_condition=1, hs300_below_ma250=1, breadth60=0.20 "
            "WHERE signal_date >= '2024-01-09'"
        )
        conn.execute("DELETE FROM fact_macro_daily WHERE signal_date >= '2024-01-16'")

    data = defense_live.build(conn, start="2024-01-02", end="2024-01-18", basket_fn=_basket)

    assert [e for e in data["events"] if e["event_type"] == "defense_recover"] == []
    states = {row["date"]: row["state"] for row in data["states"]}
    assert states["2024-01-16"] == "defense"
    decisions = {row["date"]: row for row in data["decisions"]}
    assert decisions["2024-01-16"]["target"] == {"D": 0.4, "T": 0.6}
