"""日度账本领域规则：决策日收盘同时买卖，持仓变化必须能由原子成交解释。"""

from __future__ import annotations

from domains.strategy.ledger import LedgerDecision, build_ledger

CAL = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"]


def _decision(
    day: str,
    effective: str,
    target: dict[str, float],
    *,
    state: str = "normal",
    sell_close: tuple[str, ...] = (),
    sell_open: tuple[str, ...] = (),
) -> LedgerDecision:
    return LedgerDecision(
        decision_date=day,
        effective_date=effective,
        state=state,
        reason=f"node {day}",
        target=tuple(sorted(target.items())),
        sell_close=sell_close,
        sell_open=sell_open,
        node_date=day,
    )


def test_decision_rebalances_at_decision_close() -> None:
    decisions = [
        _decision("2024-01-02", "2024-01-03", {"A": 0.5, "B": 0.5}),
        _decision("2024-01-04", "2024-01-05", {"B": 0.5, "C": 0.5}, sell_close=("A",)),
    ]

    result = build_ledger(CAL, decisions, end_date="2024-01-08")
    by_day = {day: {p["code"]: p["weight"] for p in rows} for day, rows in result.positions_by_day.items()}

    # 决策日收盘同时完成卖出和买入，不再出现“次日开盘买、当天收盘卖”的日内往返。
    assert by_day["2024-01-02"] == {"A": 0.5, "B": 0.5}
    assert by_day["2024-01-03"] == {"A": 0.5, "B": 0.5}
    assert by_day["2024-01-04"] == {"B": 0.5, "C": 0.5}
    assert by_day["2024-01-05"] == {"B": 0.5, "C": 0.5}
    assert by_day["2024-01-08"] == {"B": 0.5, "C": 0.5}

    # 开盘后、收盘前仍是旧持仓，用来解释当天收益；收盘后才是新目标。
    start = {day: {p["code"]: p["weight"] for p in rows} for day, rows in result.positions_start_by_day.items()}
    assert start["2024-01-04"] == {"A": 0.5, "B": 0.5}
    assert start["2024-01-05"] == {"B": 0.5, "C": 0.5}

    trades = [(t["trade_date"], t["code"], t["action"], t["timing"]) for t in result.trades]
    assert trades == [
        ("2024-01-02", "A", "buy", "close"),
        ("2024-01-02", "B", "buy", "close"),
        ("2024-01-04", "A", "sell", "close"),
        ("2024-01-04", "C", "buy", "close"),
    ]


def test_defense_switch_sells_at_trigger_close_and_starts_next_day() -> None:
    decisions = [
        _decision("2024-01-02", "2024-01-03", {"A": 0.5, "B": 0.5}),
        _decision(
            "2024-01-04",
            "2024-01-05",
            {"D": 0.4, "E": 0.2},
            state="defense",
            sell_close=("A", "B"),
        ),
    ]

    result = build_ledger(CAL, decisions, end_date="2024-01-05")
    by_day = {day: {p["code"]: p["weight"] for p in rows} for day, rows in result.positions_by_day.items()}
    states = {row["date"]: row["state"] for row in result.states}

    # 触发日收盘同时卖出 A/B 并买入 D/E，不再拖到次日开盘。
    assert by_day["2024-01-04"] == {"D": 0.4, "E": 0.2}
    assert by_day["2024-01-05"] == {"D": 0.4, "E": 0.2}
    start = {day: {p["code"]: p["weight"] for p in rows} for day, rows in result.positions_start_by_day.items()}
    assert start["2024-01-04"] == {"A": 0.5, "B": 0.5}
    assert start["2024-01-05"] == {"D": 0.4, "E": 0.2}
    assert states["2024-01-04"] == "normal"
    assert states["2024-01-05"] == "defense"

    trades = [t for t in result.trades if t["trade_date"] == "2024-01-04"]
    assert {t["code"] for t in trades} == {"A", "B", "D", "E"}
    assert {t["timing"] for t in trades} == {"close"}


def test_weight_adjustment_is_an_atomic_buy_or_sell() -> None:
    decisions = [
        _decision("2024-01-02", "2024-01-03", {"A": 0.5, "B": 0.5}),
        _decision("2024-01-04", "2024-01-05", {"A": 0.7, "B": 0.3}),
    ]

    result = build_ledger(CAL, decisions, end_date="2024-01-05")
    by_day = {day: {p["code"]: p["weight"] for p in rows} for day, rows in result.positions_by_day.items()}
    # 加仓和减仓都在决策日收盘完成。
    assert by_day["2024-01-04"] == {"A": 0.7, "B": 0.3}
    assert by_day["2024-01-05"] == {"A": 0.7, "B": 0.3}

    trades = {(t["trade_date"], t["code"], t["action"]): t for t in result.trades}
    assert trades[("2024-01-04", "B", "sell")]["delta_weight"] == -0.2
    assert trades[("2024-01-04", "A", "buy")]["delta_weight"] == 0.2


def test_no_trade_for_unchanged_holdings() -> None:
    decisions = [
        _decision("2024-01-02", "2024-01-03", {"A": 0.5, "B": 0.5}),
        _decision("2024-01-04", "2024-01-05", {"A": 0.5, "B": 0.5}),
    ]

    result = build_ledger(CAL, decisions, end_date="2024-01-05")
    assert [(t["trade_date"], t["code"], t["action"]) for t in result.trades] == [
        ("2024-01-02", "A", "buy"),
        ("2024-01-02", "B", "buy"),
    ]
