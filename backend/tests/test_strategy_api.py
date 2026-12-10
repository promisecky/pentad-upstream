"""/api/strategies 的实体读取契约。"""

from __future__ import annotations

import pytest

from domains.entities import StrategyId
from domains.facts import store as analytics_repo
from domains.shared import cache as read_model
from domains.shared.db import get_conn
from domains.strategy import store as strategy_store
from pages.strategy.backtest import router as backtest_router
from pages.strategy.today import router as today_router
from pages.strategy.trades import router as trades_router


def _seed() -> None:
    conn = get_conn()
    strategy_store.replace_ranking(
        conn,
        "core",
        "2026-11-19",
        "weekly",
        [{"rank": 1, "code": "510300", "score": 0.66, "source": "test"}],
    )
    strategy_store.replace_state(
        conn, [{"strategy_id": "core", "date": "2026-11-19", "state": "normal", "node_date": "2026-11-19"}]
    )
    strategy_store.replace_holdings(
        conn,
        "core",
        "2026-11-19",
        [{"effective_date": "2026-11-19", "code": "510300", "weight": 0.2, "entry_date": "2026-11-19"}],
    )
    strategy_store.replace_nav(
        conn,
        "core",
        [
            {"date": "2026-11-18", "nav": 1.0, "daily_return": 0.0, "drawdown": 0.0},
            {"date": "2026-11-19", "nav": 1.01, "daily_return": 0.01, "drawdown": 0.0},
        ],
    )


def test_strategy_api_reads_entities() -> None:
    _seed()
    state = trades_router.state("core", "2026-11-19")
    assert state["state"] == "normal"
    hold = trades_router.holdings("core", "2026-11-19")
    assert hold["holdings"][0]["code"] == "510300"
    nav = trades_router.nav("core", "2026-11-18", "2026-11-19")
    assert nav["stats"]["cumulative"] == 0.01
    rank = trades_router.ranking("core", "2026-11-19", "weekly")
    assert rank["rows"][0]["code"] == "510300"


def test_defense_trigger_event_includes_nav_start_and_end() -> None:
    _seed()
    conn = get_conn()
    strategy_store.replace_events(
        conn,
        "defense",
        [
            {
                "event_date": "2026-11-18",
                "event_type": "defense_trigger",
                "from_state": "normal",
                "to_state": "defense",
                "node_date": "2026-11-19",
                "reason": "test",
            }
        ],
    )
    strategy_store.replace_nav(
        conn,
        "defense",
        [
            {"date": "2026-11-18", "nav": 2.0, "daily_return": 0.0},
            {"date": "2026-11-19", "nav": 2.02, "daily_return": 0.01},
        ],
    )
    analytics_repo.ensure_schema(conn)
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO fact_macro_daily "
            "(signal_date, hs300_close, hs300_ma250, hs300_below_ma250, breadth60, breadth_threshold, risk_condition) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("2026-11-18", 3900.0, 4000.0, 1, 0.20, 0.30, 1),
        )
        conn.executemany(
            "INSERT OR REPLACE INTO factor_defense_daily "
            "(signal_date, code, hard_floor_pass, defense_score, selected, selection_status) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [
                ("2026-11-18", "515020", 1, 0.9, 1, "入选"),
                ("2026-11-18", "515300", 1, 0.8, 0, "MA60 水下"),
            ],
        )

    data = trades_router.events("defense", "2026-11-18", "2026-11-19")
    event = data["events"][0]

    assert event["nav_start"] == pytest.approx(2.0)
    assert event["nav_end"] == pytest.approx(2.02)
    assert event["breadth60"] == pytest.approx(0.20)
    assert event["breadth_threshold"] == pytest.approx(0.30)
    assert event["hs300_below_ma250"] is True
    assert event["risk_condition"] is True
    assert event["candidate_count"] == 2
    assert event["ma60_above"] == 1


def test_strategy_nodes_include_nav_start_and_end() -> None:
    """节点行要能直接看到这一段开始/结束时的策略净值。"""
    _seed()
    conn = get_conn()
    strategy_store.replace_state(
        conn,
        [
            {"strategy_id": "core", "date": "2026-11-19", "state": "normal", "node_date": "2026-11-19"},
            {"strategy_id": "core", "date": "2026-11-26", "state": "normal", "node_date": "2026-11-26"},
        ],
    )
    strategy_store.replace_nav(
        conn,
        "core",
        [
            {"date": "2026-11-18", "nav": 1.0, "daily_return": 0.0},
            {"date": "2026-11-19", "nav": 1.01, "daily_return": 0.01},
            {"date": "2026-11-26", "nav": 1.05, "daily_return": 0.0},
        ],
    )

    data = trades_router.nodes("core")
    node = next(n for n in data["nodes"] if n["signal_date"] == "2026-11-19")

    assert node["nav_start"] == pytest.approx(1.01)
    assert node["nav_end"] == pytest.approx(1.05)


def test_strategy_api_rejects_unknown_strategy() -> None:
    try:
        trades_router.state("nope", "2026-11-19")
    except Exception as e:  # HTTPException
        assert getattr(e, "status_code", None) == 404
    else:
        raise AssertionError("unknown strategy must fail")


def test_compare_meta_exposes_as_of_and_cache_revision() -> None:
    """对比缓存探测：as_of 跟随净值，revision 由计算层 bump。"""
    _seed()
    first = backtest_router.compare_meta()
    assert first["as_of"] == "2026-11-19"
    assert first["revision"]
    conn = get_conn()
    strategy_store.replace_nav(
        conn,
        "core",
        [
            {"date": "2026-11-18", "nav": 1.0, "daily_return": 0.0, "drawdown": 0.0},
            {"date": "2026-11-19", "nav": 1.01, "daily_return": 0.01, "drawdown": 0.0},
            {"date": "2026-11-20", "nav": 1.02, "daily_return": 0.0099, "drawdown": 0.0},
        ],
    )
    read_model.bump_read_models(conn)
    second = backtest_router.compare_meta()
    assert second["as_of"] == "2026-11-20"
    assert second["revision"] != first["revision"]


def test_compare_includes_macro_daily_states_holdings_and_returns() -> None:
    """对比 API 必须能回答：当日状态、持仓、单日涨跌、组合涨跌与防御条件。"""
    dates = ["2024-01-02", "2024-01-03", "2024-01-04"]
    conn = get_conn()
    analytics_repo.ensure_schema(conn)
    with conn:
        conn.executemany(
            "INSERT INTO etfs (code, name, fund_type) VALUES (?, ?, '指数型-股票')",
            [("510300", "沪深300ETF测试"), ("510500", "中证500ETF测试")],
        )
        conn.execute("INSERT INTO etfs (code, name, fund_type) VALUES ('511010', '国债ETF测试', '债券型')")
        conn.executemany(
            "INSERT INTO etf_daily (date, code, close) VALUES (?, ?, ?)",
            [
                ("2024-01-01", "510300", 1.0),
                ("2024-01-01", "511010", 1.0),
                ("2024-01-02", "510300", 1.0),
                ("2024-01-02", "511010", 1.0),
                ("2024-01-03", "510300", 1.1),
                ("2024-01-03", "511010", 1.0),
                ("2024-01-04", "510300", 1.2),
                ("2024-01-04", "511010", 1.0),
            ],
        )
        conn.executemany(
            "INSERT INTO fact_macro_daily "
            "(signal_date, hs300_close, hs300_ma250, hs300_below_ma250, breadth60, breadth_threshold, risk_condition) "
            "VALUES (?, 4000, 4100, 1, 0.25, 0.30, 1)",
            [(d,) for d in dates],
        )
    for day in dates:
        for sid, state, reason in (
            ("core", "normal", "5日节点"),
            ("gated", "cash", "ma250_below_cash"),
            ("defense", "defense", "defense_trigger=2024-01-02"),
        ):
            strategy_store.replace_state(
                conn,
                [{"strategy_id": sid, "date": day, "state": state, "reason": reason, "node_date": "2024-01-02"}],
            )
    for sid in ("core", "gated", "defense"):
        strategy_store.replace_nav(
            conn,
            sid,
            [{"date": day, "nav": 1.0, "daily_return": 0.0, "drawdown": 0.0} for day in dates],
        )
    strategy_store.replace_holdings(
        conn, "core", "2024-01-02", [{"code": "510300", "weight": 1.0, "entry_date": "2024-01-02"}]
    )
    # 现金段即使残留了节点持仓，对比 API 也必须清空。
    strategy_store.replace_holdings(
        conn, "gated", "2024-01-02", [{"code": "510300", "weight": 1.0, "entry_date": "2024-01-02"}]
    )
    strategy_store.replace_holdings(
        conn,
        "defense",
        "2024-01-02",
        [
            {"code": "511010", "weight": 0.6, "entry_date": "2024-01-02"},
            {"code": "510300", "weight": 0.4, "entry_date": "2024-01-02"},
        ],
    )
    analytics_repo.replace_defense(
        conn,
        "2024-01-02",
        [
            {
                "code": "510300",
                "defense_score": 0.79,
                "down_capture": -0.5,
                "down_excess": 0.01,
                "beta60": -0.3,
                "vol60": 0.12,
                "dd120": 0.0,
                "amount_yi": 1.0,
                "hard_floor_pass": True,
                "corr_max": 0.2,
                "selected": True,
                "selection_status": "入选",
            }
        ],
    )

    data = backtest_router.compare("2024-01-02", "2024-01-04")

    assert data["dates"] == dates
    assert data["names"]["510300"] == "沪深300ETF测试"
    assert len(data["macro"]) == 3
    assert data["macro"][0]["hs300_below_ma250"] is True
    assert data["macro"][0]["breadth60"] == 0.25

    by_id = {s["strategy_id"]: s for s in data["strategies"]}
    core = by_id["core"]["days"]
    assert core[0]["state"] == "normal"
    assert core[0]["holdings"] == [{"code": "510300", "weight": 1.0, "pct": 0.0}]
    assert core[1]["holdings"][0]["pct"] == 0.1
    assert core[1]["day_return"] == 0.1

    gated = by_id["gated"]["days"]
    assert gated[0]["state"] == "cash"
    assert gated[0]["holdings"] == []
    assert gated[0]["day_return"] == 0

    defense = by_id["defense"]["days"]
    assert defense[0]["state"] == "defense"
    assert defense[0]["state_reason"] == "defense_trigger=2024-01-02"
    holdings = {h["code"]: h for h in defense[0]["holdings"]}
    assert holdings["510300"]["score"] == 0.79
    assert holdings["510300"]["down_capture"] == -0.5
    assert defense[1]["day_return"] == 0.04  # 0.6*0 + 0.4*10%


def test_defense_nodes_expose_rank_return_and_selection_reason() -> None:
    """防御节点明细要和原始节点一样能回答：排名、区间收益、动作、为什么入选。"""
    conn = get_conn()
    with conn:
        conn.executemany(
            "INSERT INTO etfs (code, name, fund_type) VALUES (?, ?, ?)",
            [
                ("510300", "沪深300ETF测试", "指数型-股票"),
                ("511010", "国债ETF测试", "债券型"),
            ],
        )
        conn.executemany(
            "INSERT INTO etf_daily (date, code, close) VALUES (?, ?, ?)",
            [
                ("2024-02-01", "510300", 1.0),
                ("2024-02-01", "511010", 1.0),
                ("2024-02-05", "510300", 1.1),
                ("2024-02-05", "511010", 1.01),
                ("2024-02-06", "510300", 1.2),
                ("2024-02-06", "511010", 1.0),
            ],
        )
    for day in ("2024-02-01", "2024-02-05"):
        strategy_store.replace_state(
            conn,
            [
                {
                    "strategy_id": "defense",
                    "date": day,
                    "state": "defense",
                    "reason": "defense_node=2024-02-01",
                    "node_date": "2024-02-01",
                }
            ],
        )
        strategy_store.replace_holdings(
            conn,
            "defense",
            day,
            [
                {"effective_date": "2024-02-01", "code": "511010", "weight": 0.6, "entry_date": "2024-02-01"},
                {"effective_date": "2024-02-01", "code": "510300", "weight": 0.4, "entry_date": "2024-02-01"},
            ],
        )
    strategy_store.replace_ranking(
        conn,
        "defense",
        "2024-02-01",
        "weekly",
        [{"rank": 1, "code": "510300", "score": 0.79, "source": "live"}],
    )
    analytics_repo.replace_defense(
        conn,
        "2024-02-01",
        [
            {
                "code": "510300",
                "defense_score": 0.79,
                "down_capture": -0.5,
                "down_excess": 0.01,
                "beta60": -0.3,
                "vol60": 0.12,
                "dd120": 0.0,
                "amount_yi": 1.0,
                "hard_floor_pass": True,
                "corr_max": 0.2,
                "selected": True,
                "selection_status": "入选",
            }
        ],
    )

    data = trades_router.nodes("defense")

    node = next(n for n in data["nodes"] if n["signal_date"] == "2024-02-01")
    holdings = {h["code"]: h for h in node["holdings"]}
    equity = holdings["510300"]
    assert equity["node_rank"] == 1
    assert equity["node_return"] == pytest.approx(0.10)
    assert equity["entry_price"] == pytest.approx(1.0)
    assert equity["exit_price"] == pytest.approx(1.1)
    assert equity["exit_date"] == "2024-02-05"
    assert equity["action"] == "buy"
    assert equity["selection_status"] == "入选"
    assert equity["ma60_ok"] is True
    assert equity["selected"] is True
    assert equity["corr_max"] == pytest.approx(0.2)
    assert equity["hard_floor_pass"] is True
    treasury = holdings["511010"]
    assert treasury["node_rank"] is None
    assert treasury["node_return"] == pytest.approx(0.01)
    assert node["return"] == pytest.approx(0.046)

    ongoing = next(n for n in data["nodes"] if n["signal_date"] == "2024-02-05")
    assert ongoing["ongoing"] is True
    live_equity = {h["code"]: h for h in ongoing["holdings"]}["510300"]
    assert live_equity["node_return"] == pytest.approx(1.2 / 1.1 - 1)
    assert live_equity["mark_date"] == "2024-02-06"
    assert live_equity["exit_date"] is None
    assert live_equity["exit_price"] is None


def _seed_live_overview() -> None:
    conn = get_conn()
    with conn:
        conn.execute("INSERT INTO etfs (code, name, fund_type) VALUES ('510300', '沪深300ETF测试', '指数型-股票')")
        conn.executemany(
            "INSERT INTO etf_daily (date, code, close) VALUES (?, ?, ?)",
            [("2026-11-19", "510300", 1.0), ("2026-11-20", "510300", 1.05)],
        )
        conn.executemany(
            "INSERT INTO trade_calendar (date) VALUES (?)",
            [("2026-11-19",), ("2026-11-20",), ("2026-11-23",)],
        )
    for sid in ("core", "gated", "defense"):
        strategy_store.replace_state(
            conn,
            [{"strategy_id": sid, "date": "2026-11-20", "state": "normal", "node_date": "2026-11-19"}],
        )
        strategy_store.replace_holdings(
            conn,
            sid,
            "2026-11-20",
            [{"effective_date": "2026-11-19", "code": "510300", "weight": 1.0, "entry_date": "2026-11-19"}],
        )
    strategy_store.replace_nav(
        conn,
        "core",
        [{"date": "2026-11-20", "nav": 1.0, "daily_return": 0.0, "drawdown": 0.0}],
    )


def test_overview_overlays_today_quotes(monkeypatch: pytest.MonkeyPatch) -> None:
    """今日页收益：盘中用现价估算，官方 as_of/净值仍截至最后收盘；非当日行情不得混入。"""
    _seed_live_overview()
    monkeypatch.setattr(today_router, "_today", lambda: "2026-11-23")
    monkeypatch.setattr(today_router.realtime, "is_trading_time", lambda: True)
    monkeypatch.setattr(
        today_router.realtime,
        "fetch_quotes",
        lambda codes, timeout=None: {"510300": {"price": 1.2, "time": "2026-11-20 15:00:00"}},
    )
    stale = today_router.overview()
    assert stale["live"] is False
    assert stale["strategies"]["core"]["day_return"] == 0.05

    def _live_quotes(codes: list[str], timeout: float | None = None):
        assert timeout == 2.0, "首屏行情必须有短超时"
        return {"510300": {"price": 1.1, "time": "2026-11-23 11:20:00"}}

    monkeypatch.setattr(today_router.realtime, "fetch_quotes", _live_quotes)
    data = today_router.overview()
    core = data["strategies"]["core"]
    assert data["live"] is True
    assert data["is_trading"] is True
    assert data["quote_as_of"] == "2026-11-23 11:20:00"
    assert data["as_of"] == "2026-11-20"
    assert core["live"] is True
    assert core["holdings"][0]["last_price"] == 1.1
    assert core["holdings"][0]["entry_return"] == pytest.approx(0.1)
    # 今日=现价/最近结算收盘(11-20)，本段=现价/节点收盘(11-19)；两者不能被算成同一个基准。
    assert core["day_return"] == 0.047619
    assert core["node_return"] == 0.1
    assert core["holdings"][0]["day_contribution"] == 0.047619
    assert core["latest_nav"]["date"] == "2026-11-20"

    monkeypatch.setattr(today_router.realtime, "fetch_quotes", lambda codes, timeout=None: {})
    fallback = today_router.overview()
    assert fallback["live"] is False
    assert fallback["strategies"]["core"]["holdings"][0]["last_price"] == 1.05


def _seed_ledger(*, settled: str, node: str, bars: list[tuple[str, float]]) -> None:
    """日度账本口径的种子：state_daily/position_daily 结算到 settled，K 线单独给。"""
    conn = get_conn()
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO etfs (code, name, fund_type) VALUES ('510300', '沪深300ETF测试', '指数型-股票')"
        )
        conn.executemany("INSERT INTO etf_daily (date, code, close) VALUES (?, '510300', ?)", bars)
        conn.executemany(
            "INSERT OR IGNORE INTO trade_calendar (date) VALUES (?)",
            [("2026-11-19",), ("2026-11-20",), ("2026-11-23",)],
        )
    for sid in ("core", "gated", "defense"):
        strategy_store.replace_state_daily(
            conn,
            sid,
            [{"date": settled, "state": "normal", "reason": "test", "decision_date": node, "node_date": node}],
        )
        strategy_store.replace_positions_daily(
            conn,
            sid,
            [{"date": settled, "code": "510300", "weight": 1.0, "entry_date": node, "signal_date": node}],
        )


def test_node_day_today_holdings_are_intraday_positions(monkeypatch: pytest.MonkeyPatch) -> None:
    """节点日收盘后：今日收益要用当天盘中持仓，收盘后的新目标单独给操作卡。"""
    from domains.entities import StrategyId

    conn = get_conn()
    with conn:
        conn.executemany(
            "INSERT INTO etfs (code, name, fund_type) VALUES (?, ?, '指数型-股票')",
            [("510300", "A"), ("510500", "B"), ("512800", "C")],
        )
        conn.executemany(
            "INSERT INTO etf_daily (date, code, close) VALUES (?, ?, ?)",
            [
                ("2026-12-03", "510300", 0.9),
                ("2026-12-03", "510500", 1.0),
                ("2026-12-09", "510300", 1.0),
                ("2026-12-09", "510500", 1.0),
                ("2026-12-10", "510300", 1.1),
                ("2026-12-10", "510500", 0.9),
                ("2026-12-10", "512800", 2.0),
            ],
        )
        conn.executemany(
            "INSERT INTO trade_calendar (date) VALUES (?)",
            [("2026-12-09",), ("2026-12-10",)],
        )
    strategy_store.replace_state(
        conn,
        [{"strategy_id": "core", "date": "2026-12-10", "state": "normal", "node_date": "2026-12-10"}],
    )
    strategy_store.replace_state_daily(
        conn,
        "core",
        [
            {
                "date": "2026-12-10",
                "state": "normal",
                "reason": "test",
                "decision_date": "2026-12-03",
                "node_date": "2026-12-03",
            }
        ],
    )
    strategy_store.replace_positions_daily(
        conn,
        "core",
        [
            {
                "date": "2026-12-09",
                "code": "510300",
                "weight": 0.5,
                "entry_date": "2026-12-03",
                "signal_date": "2026-12-03",
            },
            {
                "date": "2026-12-09",
                "code": "510500",
                "weight": 0.5,
                "entry_date": "2026-12-03",
                "signal_date": "2026-12-03",
            },
            {
                "date": "2026-12-10",
                "code": "510300",
                "weight": 0.5,
                "entry_date": "2026-12-03",
                "signal_date": "2026-12-03",
            },
            {
                "date": "2026-12-10",
                "code": "512800",
                "weight": 0.5,
                "entry_date": "2026-12-10",
                "signal_date": "2026-12-10",
            },
        ],
    )
    strategy_store.replace_trade_ledger(
        conn,
        "core",
        [
            {
                "trade_date": "2026-12-10",
                "signal_date": "2026-12-10",
                "code": "510500",
                "action": "sell",
                "prev_weight": 0.5,
                "target_weight": 0.0,
                "delta_weight": -0.5,
                "timing": "close",
            },
            {
                "trade_date": "2026-12-10",
                "signal_date": "2026-12-10",
                "code": "512800",
                "action": "buy",
                "prev_weight": 0.0,
                "target_weight": 0.5,
                "delta_weight": 0.5,
                "timing": "close",
            },
        ],
    )

    same_day = today_router._strategy_today(conn, StrategyId.CORE, "2026-12-10", today="2026-12-10")  # noqa: SLF001
    assert same_day["latest_node"] == "2026-12-10"
    assert [row["code"] for row in same_day["holdings"]] == ["510300", "512800"]
    assert [row["code"] for row in same_day["today_holdings"]] == ["510300", "510500"]
    assert same_day["today_day_return"] == pytest.approx(0.0)  # 0.5*+10% + 0.5*-10%

    next_day = today_router._strategy_today(conn, StrategyId.CORE, "2026-12-10", today="2026-12-11")  # noqa: SLF001
    assert next_day["today_holdings"] is None
    assert [row["code"] for row in next_day["holdings"]] == ["510300", "512800"]

    # 周五 09:30 前仍显示周四盘中持仓；09:30 后调用方不再传 show_day。
    preopen = today_router._strategy_today(  # noqa: SLF001
        conn, StrategyId.CORE, "2026-12-10", today="2026-12-11", show_day=True
    )
    assert [row["code"] for row in preopen["today_holdings"]] == ["510300", "510500"]


def test_strategy_plan_separates_trim_from_hold() -> None:
    """防御反波动权重只降一点时，ledger 是 sell、node 表却写 hold；计划必须显示减仓。"""
    from domains.entities import StrategyId

    conn = get_conn()
    with conn:
        conn.executemany(
            "INSERT INTO etfs (code, name, fund_type) VALUES (?, ?, '指数型-股票')",
            [("510300", "A"), ("510500", "B")],
        )
        conn.executemany(
            "INSERT INTO etf_daily (date, code, close) VALUES (?, ?, ?)",
            [
                ("2026-12-09", "510300", 1.0),
                ("2026-12-09", "510500", 1.0),
                ("2026-12-10", "510300", 1.05),
                ("2026-12-10", "510500", 1.0),
            ],
        )
        conn.executemany(
            "INSERT INTO trade_calendar (date) VALUES (?)",
            [("2026-12-10",), ("2026-12-11",)],
        )
    strategy_store.replace_trades(
        conn,
        "defense",
        "2026-12-10",
        [
            {"trade_date": "2026-12-10", "code": "510300", "action": "hold", "weight": 0.137301, "price": 1.05},
            {"trade_date": "2026-12-10", "code": "510500", "action": "sell", "weight": None, "price": 1.0},
        ],
    )
    strategy_store.replace_trade_ledger(
        conn,
        "defense",
        [
            {
                "trade_date": "2026-12-10",
                "signal_date": "2026-12-10",
                "code": "510300",
                "action": "sell",
                "prev_weight": 0.145982,
                "target_weight": 0.137301,
                "delta_weight": -0.008681,
                "price": 1.05,
                "timing": "close",
            },
            {
                "trade_date": "2026-12-10",
                "signal_date": "2026-12-10",
                "code": "510500",
                "action": "sell",
                "prev_weight": 0.116665,
                "target_weight": 0.0,
                "delta_weight": -0.116665,
                "price": 1.0,
                "timing": "close",
            },
        ],
    )

    plan = today_router._strategy_plan(  # noqa: SLF001
        conn, StrategyId.DEFENSE, "2026-12-10", {"state": {"node_date": "2026-12-03"}}
    )
    assert plan is not None
    assert plan["hold"] == []
    assert [row["code"] for row in plan["sell"]] == ["510500"]
    assert [row["code"] for row in plan["trim"]] == ["510300"]
    assert plan["trim"][0]["prev_weight"] == pytest.approx(0.145982)
    assert plan["trim"][0]["target_weight"] == pytest.approx(0.137301)
    assert plan["trim"][0]["day_return"] == pytest.approx(0.05)
    assert plan["effective_date"] == "2026-12-11"


def test_overview_uses_ledger_date_when_bars_run_ahead(monkeypatch: pytest.MonkeyPatch) -> None:
    """K 线先落库、账本未结算时，官方 as_of 必须停在账本日，涨跌只用现价估算。"""
    _seed_ledger(
        settled="2026-11-20",
        node="2026-11-19",
        bars=[("2026-11-19", 1.0), ("2026-11-20", 1.05), ("2026-11-23", 1.06)],
    )
    monkeypatch.setattr(today_router, "_today", lambda: "2026-11-23")
    monkeypatch.setattr(today_router.realtime, "is_trading_time", lambda: True)
    monkeypatch.setattr(
        today_router.realtime,
        "fetch_quotes",
        lambda codes, timeout=None: {"510300": {"price": 1.1, "time": "2026-11-23 11:20:00"}},
    )

    data = today_router.overview()

    assert data["as_of"] == "2026-11-20"
    assert data["live"] is True
    for sid in ("core", "gated", "defense"):
        assert data["strategies"][sid]["as_of"] == data["as_of"]
    core = data["strategies"]["core"]
    assert core["holdings"][0]["day_return"] == pytest.approx(1.1 / 1.05 - 1, abs=1e-6)
    assert core["day_return"] == pytest.approx(1.1 / 1.05 - 1, abs=1e-6)
    assert core["node_return"] == pytest.approx(0.1)


def test_overview_skips_live_when_ledger_lags_more_than_one_day(monkeypatch: pytest.MonkeyPatch) -> None:
    """结算链落后超过一个交易日时不做现价估算，避免多日涨跌被标成「今日」。"""
    _seed_ledger(
        settled="2026-11-19",
        node="2026-11-19",
        bars=[("2026-11-19", 1.0), ("2026-11-20", 1.05), ("2026-11-23", 1.06)],
    )
    monkeypatch.setattr(today_router, "_today", lambda: "2026-11-23")
    monkeypatch.setattr(today_router.realtime, "is_trading_time", lambda: True)

    def _no_quotes(codes: list[str], timeout: float | None = None):
        raise AssertionError("账本落后超过一个交易日时不应取现价")

    monkeypatch.setattr(today_router.realtime, "fetch_quotes", _no_quotes)

    data = today_router.overview()

    assert data["as_of"] == "2026-11-19"
    assert data["live"] is False
    assert data["quote_as_of"] is None


def test_overview_does_not_estimate_when_already_settled(monkeypatch: pytest.MonkeyPatch) -> None:
    """账本已结算到当天时以官方收盘为准，即使时钟仍在交易时段也不叠加现价。"""
    _seed_ledger(
        settled="2026-11-23",
        node="2026-11-19",
        bars=[("2026-11-19", 1.0), ("2026-11-20", 1.05), ("2026-11-23", 1.06)],
    )
    monkeypatch.setattr(today_router, "_today", lambda: "2026-11-23")
    monkeypatch.setattr(today_router.realtime, "is_trading_time", lambda: True)

    def _no_quotes(codes: list[str], timeout: float | None = None):
        raise AssertionError("已结算不应取现价")

    monkeypatch.setattr(today_router.realtime, "fetch_quotes", _no_quotes)

    data = today_router.overview()

    assert data["as_of"] == "2026-11-23"
    assert data["live"] is False
    assert data["is_trading"] is False
    assert data["strategies"]["core"]["as_of"] == "2026-11-23"


def test_strategy_plan_groups_latest_node_actions_and_marks_pending() -> None:
    """最近节点的持有/买入/卖出要能直接给今日页；账本未推进时标 pending。"""
    conn = get_conn()
    strategy_store.ensure_schema(conn)
    strategy_store.replace_trades(
        conn,
        "core",
        "2026-11-26",
        [
            {"trade_date": "2026-11-26", "code": "A", "action": "hold", "weight": 0.5},
            {"trade_date": "2026-11-26", "code": "B", "action": "buy", "weight": 0.5},
            {"trade_date": "2026-11-26", "code": "C", "action": "sell"},
        ],
    )

    plan = today_router._strategy_plan(  # noqa: SLF001
        conn,
        StrategyId.CORE,
        "2026-11-26",
        {"state": {"node_date": "2026-11-19"}},
    )
    assert plan is not None
    assert plan["pending"] is True
    assert [row["code"] for row in plan["hold"]] == ["A"]
    assert [row["code"] for row in plan["buy"]] == ["B"]
    assert [row["code"] for row in plan["sell"]] == ["C"]
    assert plan["trade_date"] == "2026-11-26"

    applied = today_router._strategy_plan(  # noqa: SLF001
        conn,
        StrategyId.CORE,
        "2026-11-26",
        {"state": {"node_date": "2026-11-26"}},
    )
    assert applied is not None
    assert applied["pending"] is False


def test_pending_plan_changes_action_label() -> None:
    """账本还没推进时，策略卡不能再说“持有至下一节点”，要和今日操作一致。"""
    base = {
        "state": {"state": "normal", "node_date": "2026-11-19"},
        "plan": {
            "pending": True,
            "node_date": "2026-11-26",
            "buy": [{"code": "A"}],
            "sell": [{"code": "B"}],
        },
    }
    core = today_router._strategy_action(  # noqa: SLF001
        StrategyId.CORE,
        base,
        as_of="2026-11-26",
        next_node="2026-12-03",
        macro=None,
    )
    assert core["code"] == "rebalance_pending"
    assert core["label"] == "执行 2026-11-26 节点调仓"

    defense = today_router._strategy_action(  # noqa: SLF001
        StrategyId.DEFENSE,
        {**base, "state": {"state": "defense", "node_date": "2026-11-19"}},
        as_of="2026-11-26",
        next_node="2026-12-03",
        macro={"risk_condition": 1},
    )
    assert defense["code"] == "defense_rebalance_pending"
    assert defense["label"] == "执行 2026-11-26 防御调仓"


def test_overview_does_not_trigger_slow_defense_build(monkeypatch: pytest.MonkeyPatch) -> None:
    """/overview 不能被防御全量计算拖住；没有缓存就返回空，由 /defense 自己算。"""
    _seed_live_overview()
    calls: list[bool] = []
    monkeypatch.setattr(today_router.defense_service, "cached_preview", lambda conn: None)
    monkeypatch.setattr(today_router.defense_service, "build_cached", lambda conn: calls.append(True) or {})

    data = today_router.overview()

    assert data["defense_preview"] is None
    assert calls == []


def test_overview_defense_preview_excludes_full_ranking(monkeypatch: pytest.MonkeyPatch) -> None:
    """/overview 只带抽屉摘要；61 行候选排名留给 /api/dailypick/defense。"""
    _seed_live_overview()
    full = {
        "as_of": "2026-12-04",
        "risk": False,
        "breadth60": 0.41,
        "threshold": 0.3,
        "entry": "x",
        "exit": "y",
        "hs300_below_ma250": False,
        "corr_cap": 0.8,
        "equity_weight": 0.4,
        "treasury": {"code": "511010", "name": "国债ETF", "weight": 0.6},
        "picks": [{"code": "510300", "name": "沪深300ETF", "weight": 0.4}],
        "candidate_count": 1,
        "ma60_filter": True,
        "ma60_above": 1,
        "ranking": [{"rank": 1, "code": "510300", "score": 1.0}],
        "note": "测试",
    }
    monkeypatch.setattr(today_router.defense_service, "cached_preview", lambda conn: full)

    preview = today_router.overview()["defense_preview"]

    assert preview is not None
    assert "ranking" not in preview
    assert preview["picks"] == full["picks"]
    assert preview["risk"] is False
    assert preview["candidate_count"] == 1


def test_defense_midweek_trigger_reads_trigger_decision_not_lock_node() -> None:
    """周中触发时 node_date 是锁定节点；Today 的排名/指标/计划要用 decision_date。"""
    conn = get_conn()
    analytics_repo.ensure_schema(conn)
    with conn:
        conn.executemany(
            "INSERT INTO etfs (code, name, fund_type) VALUES (?, ?, '指数型-股票')",
            [("D", "防御D"), ("T", "国债T")],
        )
        conn.executemany(
            "INSERT INTO trade_calendar (date) VALUES (?)",
            [("2026-09-09",), ("2026-09-10",), ("2026-09-11",), ("2026-09-16",)],
        )
        conn.executemany(
            "INSERT INTO etf_daily (date, code, close) VALUES (?, ?, ?)",
            [
                ("2026-09-09", "D", 1.0),
                ("2026-09-10", "D", 1.1),
                ("2026-09-11", "D", 1.2),
                ("2026-09-09", "T", 1.0),
                ("2026-09-10", "T", 1.0),
                ("2026-09-11", "T", 1.0),
            ],
        )
        conn.executemany(
            "INSERT INTO factor_defense_daily "
            "(signal_date, code, hard_floor_pass, defense_score, selected, selection_status) "
            "VALUES (?, ?, 1, ?, 1, '入选')",
            [("2026-09-10", "D", 0.9), ("2026-09-10", "T", 0.8), ("2026-09-16", "D", 0.1), ("2026-09-16", "T", 0.2)],
        )

    strategy_store.replace_state_daily(
        conn,
        "defense",
        [
            {
                "date": "2026-09-11",
                "state": "defense",
                "reason": "defense_trigger=2026-09-10",
                "decision_date": "2026-09-10",
                "node_date": "2026-09-16",
                "decision_kind": "defense_trigger",
                "source": "ledger",
            }
        ],
    )
    strategy_store.replace_positions_daily(
        conn,
        "defense",
        [
            {"date": "2026-09-11", "code": "D", "weight": 0.4, "entry_date": "2026-09-10", "signal_date": "2026-09-10"},
            {"date": "2026-09-11", "code": "T", "weight": 0.6, "entry_date": "2026-09-10", "signal_date": "2026-09-10"},
        ],
    )
    strategy_store.replace_ranking(
        conn, "defense", "2026-09-10", "weekly",
        [{"rank": 1, "code": "D", "score": 0.9}, {"rank": 2, "code": "T", "score": 0.8}],
    )
    strategy_store.replace_ranking(
        conn, "defense", "2026-09-16", "weekly",
        [{"rank": 9, "code": "D", "score": 0.1}, {"rank": 10, "code": "T", "score": 0.2}],
    )
    strategy_store.replace_trades(
        conn, "defense", "2026-09-10",
        [
            {
                "trade_date": "2026-09-10", "code": "D", "action": "buy",
                "weight": 0.4, "price": 1.1, "reason": "defense_trigger=2026-09-10",
            },
            {
                "trade_date": "2026-09-10", "code": "T", "action": "buy",
                "weight": 0.6, "price": 1.0, "reason": "defense_trigger=2026-09-10",
            },
        ],
    )

    data = today_router._strategy_today(conn, StrategyId.DEFENSE, "2026-09-11")  # noqa: SLF001

    assert data["state"]["decision_date"] == "2026-09-10"
    assert data["state"]["node_date"] == "2026-09-16"
    assert data["segment_start"] == "2026-09-10"
    holdings = {row["code"]: row for row in data["holdings"]}
    assert holdings["D"]["node_rank"] == 1
    assert holdings["T"]["node_rank"] == 2
    assert holdings["D"]["score"] == pytest.approx(0.9)

    plan_node = today_router._strategy_plan_node(StrategyId.DEFENSE, data, "2026-09-09")  # noqa: SLF001
    assert plan_node == "2026-09-10"
    plan = today_router._strategy_plan(conn, StrategyId.DEFENSE, plan_node, data)  # noqa: SLF001
    assert plan is not None
    assert plan["node_date"] == "2026-09-10"
    assert {row["code"] for row in plan["buy"]} == {"D", "T"}


def test_overview_exposes_next_node_close_and_cycle_day(monkeypatch: pytest.MonkeyPatch) -> None:
    """节点倒计时的权威字段：15:00 收盘时间 + 交易日周期进度。"""
    _seed_live_overview()
    conn = get_conn()
    with conn:
        conn.executemany(
            "INSERT OR IGNORE INTO trade_calendar (date) VALUES (?)",
            [("2026-11-24",), ("2026-11-25",), ("2026-11-26",)],
        )
        conn.execute("INSERT OR IGNORE INTO fitted_core_summary (signal_date) VALUES ('2026-11-19')")
    monkeypatch.setattr(today_router, "_today", lambda: "2026-11-24")
    monkeypatch.setattr(today_router.realtime, "is_trading_time", lambda: False)
    monkeypatch.setattr(today_router.realtime, "fetch_quotes", lambda codes, timeout=None: {})

    data = today_router.overview()

    assert data["next_node"] == "2026-11-26"
    assert data["next_node_at_ms"] == today_router.data_clock.at_ms("2026-11-26", 15, 0)
    assert data["node_cycle_day"] == 3  # 11-20 / 11-23 / 11-24
    assert data["node_cycle_length"] == 5
    assert data["server_now_ms"] > 0
    assert data["trading_day"] is True
    assert data["market_open"] is False
