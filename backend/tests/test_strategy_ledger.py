"""日度账本集成：从节点决策生成每日持仓与原子成交，供 Today/Trades/Compare 共用。"""

from __future__ import annotations

import json
import sqlite3

import pytest

from domains.shared.db import get_conn
from domains.strategy import store as strategy_store
from pages.strategy.today import router as today_router
from pages.strategy.trades import router as trades_router
from pipelines.build import ledger as strategy_ledger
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
    from domains.scoring.core import store as core_store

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
    from domains.facts import store as analytics_repo
    from domains.scoring.core import store as core_store

    core_store.ensure_schema(conn)
    strategy_store.ensure_schema(conn)
    analytics_repo.ensure_schema(conn)
    with conn:
        conn.executemany("INSERT OR REPLACE INTO trade_calendar (date) VALUES (?)", [(d,) for d in DAYS])
        for code, bars in PRICES.items():
            conn.executemany(
                "INSERT OR REPLACE INTO etf_daily (date, code, open, close, volume) VALUES (?, ?, ?, ?, ?)",
                [(day, code, o, c, 1_000_000) for day, (o, c) in zip(DAYS, bars)],
            )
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


def test_core_ledger_records_daily_positions_and_atomic_trades() -> None:
    conn = get_conn()
    _seed(conn)
    strategy_sync.sync_all(conn)

    # 决策日收盘同时买卖；01-02 收盘后即持有 A/B。
    assert {r["code"]: r["weight"] for r in strategy_store.positions_on(conn, "core", "2024-01-02")} == {
        "510300": 0.5,
        "510500": 0.5,
    }
    # 01-09 节点收盘直接卖出 510500、加仓 510300，01-09 收盘后只剩 510300。
    assert [r["code"] for r in strategy_store.positions_on(conn, "core", "2024-01-09")] == ["510300"]
    assert [r["code"] for r in strategy_store.positions_on(conn, "core", "2024-01-16")] == ["510300"]

    trades = strategy_store.trade_ledger(conn, "core")
    assert {t["action"] for t in trades} == {"buy", "sell"}, "账本只能是原子成交, 不能有 hold"
    assert [(t["trade_date"], t["code"], t["action"], t["timing"]) for t in trades] == [
        ("2024-01-02", "510300", "buy", "close"),
        ("2024-01-02", "510500", "buy", "close"),
        # 持仓从 2 只降到 1 只：510300 的等权权重从 0.5 提到 1.0，也必须有一条原子加仓。
        ("2024-01-09", "510300", "buy", "close"),
        ("2024-01-09", "510500", "sell", "close"),
    ]

    states = strategy_store.state_daily(conn, "core")
    assert states[0]["date"] == "2024-01-09"
    assert states[0]["state"] == "normal"


def test_gated_ledger_goes_cash_on_next_day_and_reopens() -> None:
    conn = get_conn()
    _seed(conn)
    strategy_sync.sync_all(conn)

    # 01-09 节点判现金：收盘卖出，01-09 收盘后空仓；01-16 节点恢复，收盘后重新持有。
    assert strategy_store.positions_on(conn, "gated", "2024-01-09") == []
    assert [r["code"] for r in strategy_store.positions_on(conn, "gated", "2024-01-16")] == ["510300"]
    assert [r["code"] for r in strategy_store.positions_on(conn, "gated", "2024-01-23")] == ["510300"]
    states = {r["date"]: r["state"] for r in strategy_store.state_daily(conn, "gated")}
    assert states["2024-01-09"] == "normal"
    assert states["2024-01-16"] == "cash"
    assert states["2024-01-23"] == "normal"


def test_ledger_positions_reconcile_with_trade_deltas() -> None:
    conn = get_conn()
    _seed(conn)
    strategy_sync.sync_all(conn)

    for strategy in ("core", "gated", "defense"):
        prev: dict[str, float] = {}
        for day in DAYS:
            today = {r["code"]: r["weight"] for r in strategy_store.positions_on(conn, strategy, day)}
            trades = [t for t in strategy_store.trade_ledger(conn, strategy) if t["trade_date"] == day]
            expected = dict(prev)
            for trade in trades:
                code = trade["code"]
                expected[code] = round(expected.get(code, 0.0) + float(trade["delta_weight"] or 0.0), 8)
                if expected[code] <= 1e-9:
                    expected.pop(code, None)
            assert today == expected, f"{strategy} {day} 持仓与成交不对账"
            prev = today


def test_ledger_api_returns_days_and_segments() -> None:
    conn = get_conn()
    _seed(conn)
    strategy_sync.sync_all(conn)

    data = trades_router.ledger("core")
    assert data["strategy_id"] == "core"
    by_day = {row["date"]: row for row in data["days"]}
    assert [p["code"] for p in by_day["2024-01-02"]["positions"]] == ["510300", "510500"]
    assert [p["code"] for p in by_day["2024-01-09"]["positions"]] == ["510300"]
    assert data["segments"][0]["start"] == "2024-01-09"
    assert data["segments"][0]["decision_date"] == "2024-01-02"
    assert data["segments"][0]["trades"][0]["trade_date"] == "2024-01-02"
    assert {t["timing"] for t in data["segments"][0]["trades"]} == {"close"}
    assert data["segments"][0]["trades"][0]["price"] is not None

    ranged = trades_router.ledger("core", start="2024-01-09")
    first = ranged["days"][0]
    assert first["date"] == "2024-01-09"
    # 区间首日仍能看到决策前持仓，而不是从空仓重新推。
    assert {p["code"]: p["weight"] for p in first["positions_start"]} == {"510300": 0.5, "510500": 0.5}
    assert {t["timing"] for t in first["trades"]} == {"close"}


def test_ledger_weekly_summary_aggregates_all_strategies_from_daily_rows() -> None:
    conn = get_conn()
    _seed(conn)
    strategy_sync.sync_all(conn)

    data = trades_router.ledger_summary("week")
    assert data["group"] == "week"
    assert data["periods"]
    first = data["periods"][0]
    assert set(first["strategies"]) == {"core", "gated", "defense"}
    core = first["strategies"]["core"]
    assert core["trade_count"] == 2
    assert core["buy_count"] == 2
    assert any(period["strategies"]["core"]["return"] is not None for period in data["periods"])

    period = next(p for p in data["periods"] if p["start"] == "2024-01-09")
    pnl = {row["code"]: row for row in period["strategies"]["core"]["holdings_pnl"]}
    assert pnl["510300"]["return"] == pytest.approx(0.1)
    assert pnl["510500"]["status"] == "sold"
    assert pnl["510500"]["return"] == pytest.approx(-0.05)


def test_holding_pnl_includes_last_day_bought_with_zero_contribution() -> None:
    bucket = [
        {
            "date": "2024-01-02",
            "positions_start": [{"code": "A", "weight": 1.0}],
            "positions": [{"code": "A", "weight": 1.0}],
            "trades": [],
        },
        {
            "date": "2024-01-03",
            "positions_start": [{"code": "A", "weight": 1.0}],
            "positions": [{"code": "A", "weight": 0.4}, {"code": "D", "weight": 0.6}],
            "trades": [{"code": "D", "action": "buy"}],
        },
    ]
    prev = {"2024-01-02": "2024-01-01", "2024-01-03": "2024-01-02"}
    prices = {
        ("A", "2024-01-01"): 1.0,
        ("A", "2024-01-02"): 1.1,
        ("A", "2024-01-03"): 1.2,
        ("D", "2024-01-02"): 1.0,
        ("D", "2024-01-03"): 1.0,
    }
    rows = strategy_ledger._holding_pnl(bucket, prev, prices)
    d = next(row for row in rows if row["code"] == "D")
    assert d["days"] == 0
    assert d["status"] == "bought"
    assert d["contribution"] == 0.0
    assert d["return"] == 0.0


def test_holding_pnl_splits_round_trip_into_continuous_spells() -> None:
    """卖出到 0 再买回必须拆成两段；贡献仍按实际持有日加总。"""
    bucket = [
        {
            "date": "2024-01-02",
            "positions_start": [{"code": "T", "weight": 0.6}],
            "positions": [{"code": "T", "weight": 0.6}],
            "trades": [],
        },
        {
            "date": "2024-01-03",
            "positions_start": [{"code": "T", "weight": 0.6}],
            "positions": [{"code": "T", "weight": 0.6}],
            "trades": [],
        },
        {
            "date": "2024-01-04",
            "positions_start": [{"code": "T", "weight": 0.6}],
            "positions": [{"code": "A", "weight": 1.0}],
            "trades": [{"code": "T", "action": "sell", "target_weight": 0.0}],
        },
        {
            "date": "2024-01-05",
            "positions_start": [{"code": "A", "weight": 1.0}],
            "positions": [{"code": "T", "weight": 0.6}],
            "trades": [{"code": "T", "action": "buy", "target_weight": 0.6}],
        },
        {
            "date": "2024-01-06",
            "positions_start": [{"code": "T", "weight": 0.6}],
            "positions": [{"code": "T", "weight": 0.6}],
            "trades": [],
        },
    ]
    prev = {
        "2024-01-02": "2024-01-01",
        "2024-01-03": "2024-01-02",
        "2024-01-04": "2024-01-03",
        "2024-01-05": "2024-01-04",
        "2024-01-06": "2024-01-05",
    }
    prices = {
        ("T", "2024-01-01"): 100.0,
        ("T", "2024-01-02"): 100.0,
        ("T", "2024-01-03"): 101.0,
        ("T", "2024-01-04"): 102.0,
        ("T", "2024-01-05"): 102.0,
        ("T", "2024-01-06"): 101.0,
        ("A", "2024-01-04"): 1.0,
        ("A", "2024-01-05"): 1.1,
    }

    rows = strategy_ledger._holding_pnl(bucket, prev, prices)
    treasury = [row for row in rows if row["code"] == "T"]
    assert len(treasury) == 2, "国债卖出后又买回，不能合并成一段"

    first = next(row for row in treasury if row["status"] == "sold")
    assert first["start_date"] == "2024-01-01"
    assert first["end_date"] == "2024-01-04"
    assert first["days"] == 3
    assert first["return"] == pytest.approx(0.02)
    assert first["contribution"] == pytest.approx(0.6 * (0.01 + 102.0 / 101.0 - 1))

    second = next(row for row in treasury if row["status"] == "bought")
    assert second["start_date"] == "2024-01-05"
    assert second["end_date"] == "2024-01-06"
    assert second["days"] == 1
    assert second["return"] == pytest.approx(101.0 / 102.0 - 1)
    assert second["contribution"] == pytest.approx(0.6 * (101.0 / 102.0 - 1))

    equity = next(row for row in rows if row["code"] == "A")
    assert equity["start_date"] == "2024-01-04"
    assert equity["end_date"] == "2024-01-05"
    assert equity["days"] == 1
    assert equity["status"] == "bought_sold", "期内买入再卖出，不能只写已卖出"
    assert equity["return"] == pytest.approx(0.1)


def test_load_materialized_rejects_incomplete_strategy_cells() -> None:
    """物化表只有防御行时不能直接回给页面；否则原始/年线会整列空白。"""
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    payload = json.dumps({key: [] for key in strategy_ledger._PAYLOAD_KEYS})
    strategy_store.replace_ledger_periods(
        conn,
        "week",
        [
            {
                "strategy_id": "defense",
                "period_key": "2024-W01",
                "label": "2024 第01周",
                "start_date": "2024-01-02",
                "end_date": "2024-01-05",
                "state_start": "defense",
                "state_end": "defense",
                "period_return": 0.0,
                "contribution_sum": 0.0,
                "contribution_gap": 0.0,
                "trade_count": 0,
                "buy_count": 0,
                "sell_count": 0,
                "turnover": 0.0,
                "payload": payload,
            }
        ],
        strategy_ledger._period_signature(conn),
        "2024-01-05",
    )

    assert strategy_ledger._load_materialized(conn, "week", None) is None


def test_ledger_weekly_return_uses_daily_positions_not_legacy_nav() -> None:
    """周/月收益必须和卡片里的日度持仓/贡献同源，不能用 legacy strategy_nav 串台。"""
    conn = get_conn()
    _seed(conn)
    strategy_sync.sync_all(conn)

    # 故意让 nav 与日度持仓不一致：如果周收益仍读 nav，这里会得到 0，而不是持仓收益。
    for sid in ("core", "gated", "defense"):
        strategy_store.replace_nav(
            conn,
            sid,
            [{"date": day, "nav": 1.0, "daily_return": 0.0, "drawdown": 0.0} for day in DAYS],
        )

    data = strategy_ledger._compute_summary(conn, "week")
    period = next(p for p in data["periods"] if p["start"] == "2024-01-09")
    core = period["strategies"]["core"]
    # 510300 +10% / 510500 -5%，各 50% → 2.5%。
    assert core["return"] == pytest.approx(0.025, abs=1e-8)
    assert core["return"] == pytest.approx(core["contribution_sum"], abs=1e-8)
    defense = period["strategies"]["defense"]
    if defense["holdings_pnl"]:
        assert defense["return"] == pytest.approx(defense["contribution_sum"], abs=1e-8)


def test_overview_exposes_daily_position_and_action() -> None:
    conn = get_conn()
    _seed(conn)
    strategy_sync.sync_all(conn)

    data = today_router.overview()
    core = data["strategies"]["core"]
    assert core["state"]["date"] == "2024-01-23"
    assert [h["code"] for h in core["holdings"]] == ["510300"]
    assert core["holdings"][0]["node_rank"] == 1
    # 今日页只讲本段：起点是最近决策节点，且持仓必须给出今日贡献。
    assert core["segment_start"] == "2024-01-16"
    assert core["segment_days"] == 1
    assert core["holdings"][0]["day_contribution"] == pytest.approx(0.1)
    assert sum(h["day_contribution"] for h in core["holdings"]) == pytest.approx(core["day_return"])
    assert core["action"]["code"] == "hold"
    assert core["action"]["next_check"] == "2024-01-23"
    assert core["action"]["next_node"] is None
    defense = data["strategies"]["defense"]
    assert defense["action"]["code"] in {"hold", "defense_trigger_pending", "defense_recovered"}


def test_node_on_latest_bar_is_executed_even_when_next_calendar_day_has_no_bar() -> None:
    """节点日就是最新行情日时，账本必须当天收盘换仓，不能等次日行情落库。"""
    from domains.scoring.core import store as core_store

    conn = get_conn()
    _seed(conn)
    with conn:
        # 下一交易日只在日历里，尚无 K 线；节点仍应生效。
        conn.execute("INSERT OR REPLACE INTO trade_calendar (date) VALUES ('2024-01-30')")
    core_store.replace_node(
        conn,
        {
            "signal_date": "2024-01-23",
            "next_rebalance": "2024-01-30",
            "generated_at": "2024-01-23 16:00:00",
            "rule_version": "attack-v1",
            "scored": 2,
            "min_aum_yi": 2.0,
        },
        [_pick("510300", 1, "hold"), _pick("510500", 2, "buy")],
    )

    strategy_ledger.rebuild(conn)

    trades = strategy_store.trade_ledger(conn, "core", "2024-01-23", "2024-01-23")
    assert ("510500", "buy", "close") in [(t["code"], t["action"], t["timing"]) for t in trades]
    assert {row["code"] for row in strategy_store.positions_on(conn, "core", "2024-01-23")} == {"510300", "510500"}
    assert strategy_ledger.segments(conn, "core")[-1]["decision_kind"] == "node"


def test_midweek_defense_trigger_truncates_core_and_does_not_duplicate_next_node() -> None:
    from domains.facts import store as analytics_repo
    from domains.scoring.core import store as core_store

    days = ["2024-02-01", "2024-02-02", "2024-02-05", "2024-02-06", "2024-02-07", "2024-02-08", "2024-02-09"]
    conn = get_conn()
    core_store.ensure_schema(conn)
    strategy_store.ensure_schema(conn)
    analytics_repo.ensure_schema(conn)
    with conn:
        conn.executemany("INSERT OR REPLACE INTO trade_calendar (date) VALUES (?)", [(day,) for day in days])
        conn.executemany(
            "INSERT OR REPLACE INTO etf_daily (date, code, open, close, volume) VALUES (?, ?, ?, ?, ?)",
            [
                (day, code, 1.0, 1.0 + index * 0.01, 1_000_000)
                for index, day in enumerate(days)
                for code in ("A", "B", "D", "E", "T")
            ],
        )
    for index in (0, 4):
        core_store.replace_node(
            conn,
            {
                "signal_date": days[index],
                "next_rebalance": days[index + 4] if index + 4 < len(days) else None,
                "generated_at": "2024-01-01 00:00:00",
                "rule_version": "attack-v1",
                "scored": 2,
                "min_aum_yi": 2.0,
            },
            [_pick("A", 1, "buy" if index == 0 else "hold"), _pick("B", 2, "buy" if index == 0 else "hold")],
        )
    strategy_store.replace_state(
        conn,
        [
            {"strategy_id": "core", "date": days[0], "state": "normal", "node_date": days[0]},
            {"strategy_id": "core", "date": days[4], "state": "normal", "node_date": days[4]},
            {"strategy_id": "defense", "date": days[0], "state": "normal", "reason": "normal", "node_date": days[0]},
            {
                "strategy_id": "defense",
                "date": days[4],
                "state": "defense",
                "reason": f"defense_trigger={days[2]}",
                "node_date": days[4],
            },
        ],
    )
    strategy_store.replace_holdings(
        conn, "core", days[0], [{"code": "A", "weight": 0.5, "entry_date": days[1], "effective_date": days[0]}]
    )
    strategy_store.replace_holdings(
        conn, "core", days[4], [{"code": "A", "weight": 0.5, "entry_date": days[1], "effective_date": days[4]}]
    )
    strategy_store.replace_holdings(
        conn,
        "defense",
        days[4],
        [
            {"code": "D", "weight": 0.4, "entry_date": days[3], "effective_date": days[4]},
            {"code": "E", "weight": 0.2, "entry_date": days[3], "effective_date": days[4]},
            {"code": "T", "weight": 0.4, "entry_date": days[3], "effective_date": days[4]},
        ],
    )
    strategy_store.replace_events(
        conn,
        "defense",
        [
            {
                "event_date": days[2],
                "event_type": "defense_trigger",
                "from_state": "normal",
                "to_state": "defense",
                "node_date": days[4],
                "reason": days[2],
            }
        ],
    )
    strategy_store.replace_trades(
        conn,
        "defense",
        days[2],
        [
            {"trade_date": days[2], "code": "D", "action": "buy", "weight": 0.4, "price": 1.0,
             "reason": "defense_trigger"},
            {"trade_date": days[2], "code": "E", "action": "buy", "weight": 0.2, "price": 1.0,
             "reason": "defense_trigger"},
            {"trade_date": days[2], "code": "T", "action": "buy", "weight": 0.4, "price": 1.0,
             "reason": "defense_trigger"},
        ],
    )
    for sid in ("core", "gated", "defense"):
        strategy_store.replace_nav(
            conn,
            sid,
            [
                {"date": day, "nav": 1.0 + index * 0.001, "daily_return": 0.0, "drawdown": 0.0}
                for index, day in enumerate(days)
            ],
        )

    strategy_ledger.rebuild(conn)

    # 触发日收盘同时卖出 core、买入防御，不再出现日内买后卖。
    assert {row["code"] for row in strategy_store.positions_on(conn, "defense", days[2])} == {"D", "E", "T"}
    assert {row["code"] for row in strategy_store.positions_on(conn, "defense", days[3])} == {"D", "E", "T"}
    assert {t["timing"] for t in strategy_store.trade_ledger(conn, "defense", days[2], days[2])} == {"close"}
    state = strategy_store.latest_state_daily(conn, "defense", days[3])
    assert state is not None and state["state"] == "defense"
    # 下一个节点不能再重复卖一次 core / 买一次防御。
    assert strategy_store.trade_ledger(conn, "defense", days[4], days[4]) == []
    sells = [t for t in strategy_store.trade_ledger(conn, "defense", days[2], days[2]) if t["action"] == "sell"]
    assert {t["code"] for t in sells} == {"A", "B"}
    summary = trades_router.ledger_summary("week")
    week = next(p for p in summary["periods"] if p["start"] <= days[2] <= p["end"])
    changes = week["strategies"]["defense"]["state_changes"]
    assert any(row["date"] == days[2] and row["state"] == "defense" for row in changes)


def test_ledger_weekly_periods_are_calendar_weeks_and_segments_are_switch_truncated() -> None:
    conn = get_conn()
    _seed(conn)
    strategy_sync.sync_all(conn)

    summary = trades_router.ledger_summary("week")
    keys = [period["key"] for period in summary["periods"]]
    assert keys == sorted(keys)
    assert all("-W" in key for key in keys)

    segments = trades_router.ledger("defense")["segments"]
    # 最后一个防御段从最新节点生效日 2024-01-23 开始；段和日度账本同源。
    assert segments[-1]["decision_date"] == "2024-01-16"
    assert segments[-1]["start"] == "2024-01-23"


def test_ledger_summary_materialized_matches_live_and_invalidates() -> None:
    conn = get_conn()
    _seed(conn)
    strategy_sync.sync_all(conn)

    meta = strategy_store.ledger_period_meta(conn, "week")
    assert meta is not None
    assert meta["signature"] == strategy_ledger._period_signature(conn)

    cached = strategy_ledger.summary(conn, "week")
    live = strategy_ledger._compute_summary(conn, "week")
    assert cached == live

    # 账本变化后签名失效：本次返回实时结果，并回填物化表供后续请求复用。
    strategy_store.replace_nav(conn, "core", strategy_store.nav(conn, "core")[:-1])
    assert strategy_store.ledger_period_meta(conn, "week")["signature"] != strategy_ledger._period_signature(conn)
    live = strategy_ledger._compute_summary(conn, "week")
    stale = strategy_ledger.summary(conn, "week")
    assert stale == live
    assert strategy_store.ledger_period_meta(conn, "week")["signature"] == strategy_ledger._period_signature(conn)
    assert strategy_ledger.summary(conn, "week") == live
    start = live["periods"][-1]["start"]
    assert strategy_ledger.summary(conn, "week", start=start) == strategy_ledger._load_materialized(conn, "week", start)


def test_ledger_summary_paginates_newest_first_and_returns_total() -> None:
    conn = get_conn()
    _seed(conn)
    strategy_sync.sync_all(conn)

    full = trades_router.ledger_summary("week")
    total = len(full["periods"])
    assert total == 4

    first = trades_router.ledger_summary("week", page=1, page_size=2)
    second = trades_router.ledger_summary("week", page=2, page_size=2)

    assert first["total"] == total
    assert second["total"] == total
    assert [period["key"] for period in first["periods"]] == [period["key"] for period in full["periods"][-2:]]
    assert [period["key"] for period in second["periods"]] == [period["key"] for period in full["periods"][:2]]
    assert not {period["key"] for period in first["periods"]} & {period["key"] for period in second["periods"]}

    beyond = trades_router.ledger_summary("week", page=9, page_size=2)
    assert beyond["periods"] == []
    assert beyond["total"] == total
    # 不传 page_size 时保持原行为：返回区间内全部周期。
    assert trades_router.ledger_summary("week")["periods"] == full["periods"]


def test_ledger_summary_start_filters_periods_without_truncating_them() -> None:
    conn = get_conn()
    _seed(conn)
    strategy_sync.sync_all(conn)

    full = strategy_ledger.summary(conn, "week")
    start = full["periods"][-2]["start"]
    filtered = strategy_ledger.summary(conn, "week", start=start)

    assert filtered["periods"]
    assert all(period["end"] >= start for period in filtered["periods"])
    assert filtered["periods"][-1] == full["periods"][-1]
    # 首周期保留整周，不做首日截断。
    assert filtered["periods"][0] == full["periods"][-2]
