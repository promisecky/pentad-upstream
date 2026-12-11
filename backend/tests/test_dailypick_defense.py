"""/api/dailypick/defense: 防御排名行附带前一交易日的排名对比基准。"""

from __future__ import annotations

import pytest

from domains.shared.db import get_conn
from pages.strategy.today import dailypick


def test_defense_preview_attaches_prev_rank(monkeypatch: pytest.MonkeyPatch) -> None:
    conn = get_conn()
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO trade_calendar (date) VALUES (?)",
            [("2026-12-09",), ("2026-12-10",)],
        )
    payload = {
        "as_of": "2026-12-10",
        "ranking": [
            {"code": "515450", "rank": 1},
            {"code": "562320", "rank": 2},
            {"code": "159798", "rank": 3},
        ],
    }
    prev_payload = {
        "as_of": "2026-12-09",
        "ranking": [
            {"code": "515450", "rank": 3},
            {"code": "562320", "rank": 1},
        ],
    }
    calls: list[tuple[str, dict[str, object]]] = []

    monkeypatch.setattr(dailypick.defense, "build_cached", lambda _conn: payload)

    def fake_build_at_cached(_conn: object, date: str, **kwargs: object) -> dict[str, object]:
        calls.append((date, kwargs))
        return prev_payload

    monkeypatch.setattr(dailypick.defense, "build_at_cached", fake_build_at_cached)

    data = dailypick.defense_preview()

    assert data["prev_rank_available"] is True
    assert {row["code"]: row["prev_rank"] for row in data["ranking"]} == {
        "515450": 3,
        "562320": 1,
        "159798": None,
    }
    assert calls == [("2026-12-09", {"with_ma60": True})]
    # 只装饰返回副本，不污染 build_cached 的进程内缓存。
    assert "prev_rank" not in payload["ranking"][0]


# ---------------------------------------------------------------------------
# 本轮防御换仓清单：目标篮子 vs 账本持仓；盘中预估 → 15:00 锁定 → 账本接管
# ---------------------------------------------------------------------------

from datetime import datetime  # noqa: E402


def _at(clock: str) -> datetime:
    return datetime.fromisoformat(f"2026-12-10T{clock}:00")


@pytest.fixture(autouse=True)
def _reset_close_round():  # noqa: ANN201 - 测试夹具
    dailypick._CLOSE_ROUND.update(date=None, data=None)
    yield
    dailypick._CLOSE_ROUND.update(date=None, data=None)


def _round_basket() -> dict[str, object]:
    return {
        "as_of": "2026-12-10",
        "risk": True,
        "ranking": [],
        "picks": [
            {"code": "512410", "name": "房地产ETF", "weight": 0.16},
            {"code": "562320", "name": "医药ETF", "weight": 0.14},
            {"code": "515450", "name": "红利低波ETF", "weight": 0.10},
        ],
        "treasury": {"code": "511010", "name": "国债ETF国泰", "weight": 0.6},
        "equity_weight": 0.4,
    }


def _patch_round_deps(monkeypatch: pytest.MonkeyPatch, *, now: datetime, state: dict | None,
                      holdings: list[dict], trades_rows: list[dict], on_node: bool) -> None:
    monkeypatch.setattr(dailypick.defense, "build_cached", lambda _conn: _round_basket())
    monkeypatch.setattr(dailypick.defense, "build_at_cached", lambda _conn, _d, **_k: {"as_of": "x", "ranking": []})
    monkeypatch.setattr(dailypick, "_now", lambda: now)
    monkeypatch.setattr(dailypick, "_is_node_day", lambda _conn, _day: on_node)
    monkeypatch.setattr(dailypick.strategy_store, "latest_state_daily", lambda _conn, _sid, _day: state)
    monkeypatch.setattr(dailypick.strategy_store, "positions_on", lambda _conn, _sid, _day: holdings)
    monkeypatch.setattr(dailypick.strategy_store, "trades", lambda _conn, _sid, _s, _e: trades_rows)


def _defense_holdings() -> list[dict]:
    return [
        {"code": "515450", "name": "红利低波ETF", "weight": 0.146},
        {"code": "510230", "name": "金融ETF", "weight": 0.14},
        {"code": "562320", "name": "医药ETF", "weight": 0.14},
        {"code": "511010", "name": "国债ETF国泰", "weight": 0.6},
    ]


def test_round_actions_diff_skips_treasury() -> None:
    actions = dailypick.defense.round_actions(_round_basket()["picks"], _defense_holdings())

    assert [i["code"] for i in actions["buy"]] == ["512410"]
    assert [i["code"] for i in actions["trim"]] == ["515450"]
    assert [i["code"] for i in actions["sell"]] == ["510230"]
    assert [i["code"] for i in actions["hold"]] == ["562320"]
    # 国债是固定底仓，不进任何买卖分组。
    assert "511010" not in {i["code"] for group in actions.values() for i in group}
    trim = actions["trim"][0]
    assert (trim["prev_weight"], trim["target_weight"]) == (0.146, 0.1)


def test_defense_round_phase_intraday_then_frozen(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_round_deps(
        monkeypatch,
        now=_at("14:30"),
        state={"state": "defense", "date": "2026-12-09", "node_date": "2026-12-03"},
        holdings=_defense_holdings(),
        trades_rows=[],
        on_node=True,
    )

    data = dailypick.defense_preview()
    assert data["round"]["phase"] == "intraday"
    assert data["round"]["trade_date"] == "2026-12-10"
    assert [i["code"] for i in data["round"]["buy"]] == ["512410"]

    # 15:00 后按收盘数据锁定；之后的行情/缓存变化不能改写本轮计划。
    monkeypatch.setattr(dailypick, "_now", lambda: _at("15:30"))
    changed = _round_basket()
    changed["picks"] = [{"code": "510230", "name": "金融ETF", "weight": 0.4}]
    monkeypatch.setattr(dailypick.defense, "build_cached", lambda _conn: changed)

    first = dailypick.defense_preview()["round"]
    second = dailypick.defense_preview()["round"]
    assert first["phase"] == "close"
    assert [i["code"] for i in first["buy"]] == ["512410"]
    assert second == first


def test_defense_round_booked_after_ledger(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_round_deps(
        monkeypatch,
        now=_at("19:00"),
        state={"state": "defense", "date": "2026-12-10", "node_date": "2026-12-10"},
        holdings=_defense_holdings(),
        trades_rows=[{"code": "512410", "action": "buy"}],
        on_node=True,
    )

    data = dailypick.defense_preview()
    assert data["round"]["phase"] == "booked"


def test_defense_round_midweek_trigger_on_normal_state(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_round_deps(
        monkeypatch,
        now=_at("14:30").replace(day=9),
        state={"state": "normal", "date": "2026-12-08", "node_date": "2026-12-03"},
        holdings=[],
        trades_rows=[],
        on_node=False,
    )

    data = dailypick.defense_preview()
    assert data["round"]["phase"] == "intraday"
    assert data["round"]["trigger"] is True
    assert [i["code"] for i in data["round"]["buy"]] == ["512410", "562320", "515450"]
    assert data["round"]["sell"] == []


def test_defense_round_none_without_risk_or_node(monkeypatch: pytest.MonkeyPatch) -> None:
    # 风险不成立：没有本轮换仓。
    _patch_round_deps(
        monkeypatch,
        now=_at("14:30"),
        state={"state": "defense", "date": "2026-12-09", "node_date": "2026-12-03"},
        holdings=_defense_holdings(),
        trades_rows=[],
        on_node=True,
    )
    monkeypatch.setattr(dailypick.defense, "build_cached", lambda _conn: {**_round_basket(), "risk": False})
    assert dailypick.defense_preview()["round"] is None

    # 防御中期、非节点日：持有到下一节点，不换仓。
    monkeypatch.setattr(dailypick.defense, "build_cached", lambda _conn: _round_basket())
    monkeypatch.setattr(dailypick, "_is_node_day", lambda _conn, _day: False)
    assert dailypick.defense_preview()["round"] is None
