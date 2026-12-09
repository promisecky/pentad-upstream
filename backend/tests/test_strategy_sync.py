"""L3 策略同步：core/gated 必须与 legacy 节点同口径，现金节点不能消失。"""

from __future__ import annotations

import sqlite3

import pytest

from domains.scoring.core import store as core_store
from domains.shared.db import get_conn
from domains.strategy import store as strategy_store
from pages.strategy.trades import router as trades_router
from pipelines.build import strategy_sync

DAYS = ["2024-01-02", "2024-01-09", "2024-01-16", "2024-01-23"]
PRICES = {
    "510300": [(0.98, 1.00), (1.05, 1.10), (1.15, 1.21), (1.30, 1.331)],
    "510500": [(2.05, 2.00), (1.88, 1.90), (1.80, 1.90), (1.90, 1.90)],
}


def _pick(code: str, rank: int, action: str, pre_rank: int | None = None) -> dict[str, object]:
    return {
        "code": code,
        "name": code,
        "core_rank": rank,
        "core_score": 1.0 - rank * 0.1,
        "held": action in {"hold", "buy"},
        "action": action,
        "pre_rank": pre_rank if pre_rank is not None else rank,
    }


def _node(conn: sqlite3.Connection, index: int, picks: list[dict[str, object]]) -> None:
    core_store.replace_node(
        conn,
        {
            "signal_date": DAYS[index],
            "next_rebalance": DAYS[index + 1],
            "generated_at": "2024-01-01 00:00:00",
            "rule_version": "attack-v1",
            "scored": len(picks),
            "min_aum_yi": 2.0,
        },
        picks,
    )


def _seed(conn: sqlite3.Connection) -> None:
    core_store.ensure_schema(conn)
    strategy_store.ensure_schema(conn)
    with conn:
        conn.executemany("INSERT OR REPLACE INTO trade_calendar (date) VALUES (?)", [(d,) for d in DAYS])
        for code, bars in PRICES.items():
            conn.executemany(
                "INSERT OR REPLACE INTO etf_daily (date, code, open, close, volume) VALUES (?, ?, ?, ?, ?)",
                [(day, code, o, c, 1_000_000) for day, (o, c) in zip(DAYS, bars)],
            )
        # 节点 1 正常；节点 2 跌破年线 → 现金；节点 3 回到年线上方。
        conn.executemany(
            "INSERT OR REPLACE INTO fact_macro_daily "
            "(signal_date, hs300_close, hs300_ma250, hs300_below_ma250, breadth60, breadth_threshold, risk_condition) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (DAYS[0], 4000.0, 3900.0, 0, 0.50, 0.30, 0),
                (DAYS[1], 3800.0, 3900.0, 1, 0.20, 0.30, 1),
                (DAYS[2], 4100.0, 3950.0, 0, 0.55, 0.30, 0),
            ],
        )
        conn.executemany(
            "INSERT OR REPLACE INTO fitted_daily_summary (signal_date, next_signal, core_mean, index_returns_json) "
            "VALUES (?, ?, ?, ?)",
            [
                (DAYS[0], DAYS[1], 0.01, '{"000300": 0.005}'),
                (DAYS[1], DAYS[2], -0.02, '{"000300": -0.01}'),
                (DAYS[2], DAYS[3], 0.03, '{"000300": 0.02}'),
            ],
        )
    _node(conn, 0, [_pick("510300", 1, "buy"), _pick("510500", 2, "buy")])
    _node(conn, 1, [_pick("510300", 1, "hold"), _pick("510500", 9, "sell", 9)])
    _node(conn, 2, [_pick("510300", 1, "hold")])


def test_core_holdings_trades_match_legacy_and_keep_real_entry_date() -> None:
    conn = get_conn()
    _seed(conn)

    strategy_sync.sync_all(conn)

    hold = strategy_store.holdings(conn, "core", DAYS[1])
    assert [h["code"] for h in hold] == ["510300"]
    # 510300 在第一个节点收盘买入；节点 2 只是继续持有。
    assert hold[0]["entry_date"] == DAYS[0]
    assert strategy_store.holdings(conn, "core", DAYS[0])[0]["entry_date"] == DAYS[0]

    trades = strategy_store.trades(conn, "core")
    assert {t["reason"] for t in trades} == {"节点调仓"}, "core 交易原因不能泄漏成 defense"


def test_gated_cash_node_is_present_and_has_zero_return() -> None:
    conn = get_conn()
    _seed(conn)

    strategy_sync.sync_all(conn)

    state = strategy_store.latest_state(conn, "gated", DAYS[1])
    assert state is not None and state["state"] == "cash"
    assert strategy_store.holdings(conn, "gated", DAYS[1]) == []

    nodes = trades_router.nodes("gated", DAYS[0], DAYS[2])["nodes"]
    by_date = {n["signal_date"]: n for n in nodes}
    assert DAYS[1] in by_date, "现金节点必须出现在节点列表里"
    assert by_date[DAYS[1]]["state"]["state"] == "cash"
    assert by_date[DAYS[1]]["return"] == 0
    assert by_date[DAYS[1]]["holdings"] == []


def test_gated_events_and_nav_dates_are_normalized() -> None:
    conn = get_conn()
    _seed(conn)

    strategy_sync.sync_all(conn)

    events = strategy_store.events(conn, "gated")
    assert [(e["event_date"], e["event_type"]) for e in events] == [
        (DAYS[1], "gate_cash"),
        (DAYS[2], "gate_reopen"),
    ]
    for strategy in ("core", "gated"):
        for point in strategy_store.nav(conn, strategy):
            assert len(point["date"]) == 10 and point["date"][4] == "-"


def test_today_api_uses_strategy_holding_and_reports_nav_as_of() -> None:
    conn = get_conn()
    _seed(conn)
    strategy_sync.sync_all(conn)

    data = trades_router.today("core")
    assert data["as_of"] == DAYS[3], "数据日取最新行情日, 持仓取最近节点"
    assert [h["code"] for h in data["holdings"]] == ["510300"]
    assert data["holdings"][0]["entry_date"] == DAYS[0]
    assert data["nav_as_of"] is not None


def test_defense_normal_copies_core_holdings_and_trades() -> None:
    conn = get_conn()
    _seed(conn)
    strategy_sync.sync_all(conn)
    strategy_store.replace_state(
        conn,
        [{"strategy_id": "defense", "date": DAYS[1], "state": "normal", "reason": "normal", "node_date": DAYS[1]}],
    )
    strategy_store.replace_holdings(
        conn, "defense", DAYS[1], [{"code": "510500", "weight": 1.0, "entry_date": DAYS[1]}]
    )
    strategy_store.replace_trades(
        conn,
        "defense",
        DAYS[1],
        [{"trade_date": DAYS[1], "code": "510500", "action": "buy", "weight": 1.0, "price": 2.0, "reason": "legacy"}],
    )

    strategy_sync._sync_defense_normal(conn)

    assert [h["code"] for h in strategy_store.holdings(conn, "defense", DAYS[1])] == ["510300"]
    trades = [t for t in strategy_store.trades(conn, "defense") if t["signal_date"] == DAYS[1]]
    assert trades and all(t["reason"] == "沿用原始" for t in trades)


def test_stats_cumulative_is_last_nav_minus_one() -> None:
    conn = get_conn()
    _seed(conn)
    strategy_store.replace_nav(
        conn,
        "core",
        [
            {"date": "2024-01-02", "nav": 1.002, "daily_return": None, "drawdown": 0.0},
            {"date": "2024-01-03", "nav": 1.01, "daily_return": 0.00798, "drawdown": 0.0},
        ],
    )
    # 起点是 1.0 前的首个净值 1.002: 累计必须是 1.01-1=0.01, 不是 1.01/1.002-1。
    assert strategy_store.stats(conn, "core")["cumulative"] == pytest.approx(0.01)


def test_delete_strategy_nodes_keeps_daily_nav_until_rebuild_finishes() -> None:
    """同步中途不能把 core/gated 的日度账本和净值先删掉，否则页面会只剩部分策略。"""
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    strategy_store.replace_state(
        conn, [{"strategy_id": "core", "date": "2024-01-02", "state": "normal", "node_date": "2024-01-02"}]
    )
    strategy_store.replace_holdings(
        conn, "core", "2024-01-02", [{"code": "510300", "weight": 1.0, "entry_date": "2024-01-02"}]
    )
    strategy_store.replace_nav(
        conn, "core", [{"date": "2024-01-02", "nav": 1.0, "daily_return": 0.0, "drawdown": 0.0}]
    )
    strategy_store.replace_state_daily(
        conn, "core", [{"date": "2024-01-02", "state": "normal", "source": "ledger"}]
    )
    strategy_store.replace_positions_daily(
        conn, "core", [{"date": "2024-01-02", "code": "510300", "weight": 1.0, "source": "ledger"}]
    )

    strategy_store.delete_strategy_nodes(conn, "core")

    assert strategy_store.latest_state(conn, "core", "2024-01-02") is None
    assert strategy_store.holdings(conn, "core", "2024-01-02") == []
    assert len(strategy_store.nav(conn, "core")) == 1
    assert len(strategy_store.state_daily(conn, "core")) == 1
    assert len(strategy_store.positions_daily(conn, "core")) == 1


def test_sync_does_not_write_migration_defense_rankings() -> None:
    """防御排名只由 live 防御链写，不能再混入 seed 迁移快照。"""
    conn = get_conn()
    _seed(conn)
    strategy_sync.sync_all(conn)

    assert conn.execute("SELECT COUNT(*) FROM strategy_ranking WHERE source='migration'").fetchone()[0] == 0
    assert (
        conn.execute(
            "SELECT COUNT(*) FROM strategy_ranking WHERE strategy_id='defense' AND source != 'live'"
        ).fetchone()[0]
        == 0
    )
