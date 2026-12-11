"""收盘自动刷新链的调度判定: 槽位是否到期、日度记录从哪天开始重算。"""

from __future__ import annotations

import sqlite3
from datetime import datetime

import pytest

from domains.marketdata.repositories import calendar as calendar_repo
from domains.scoring.core import store as core_store
from domains.shared.db import get_conn
from pipelines.refresh import chain as refresh_chain
from pipelines.refresh import scheduler

NODE_DAYS = ["2015-01-05", "2015-01-06", "2015-01-07", "2015-01-08", "2015-01-09", "2015-01-12"]


def _seed_node(
    conn: sqlite3.Connection,
    node: str = NODE_DAYS[-1],
    complete: int = 0,
    rule_version: str = "attack-v1",
) -> None:
    calendar_repo.replace_all(NODE_DAYS)
    core_store.replace_node(
        conn,
        {
            "signal_date": node,
            "next_rebalance": None,
            "generated_at": "x",
            "rule_version": rule_version,
            "scored": 0,
            "min_aum_yi": 2.0,
            "complete": bool(complete),
        },
        [],
    )


def _seed_shares(conn: sqlite3.Connection, day: str) -> None:
    with conn:
        conn.execute("INSERT INTO etf_shares (date, code, shares_yi) VALUES (?, '510300', 10)", (day,))


@pytest.fixture(autouse=True)
def _reset_slots() -> None:
    scheduler._DONE.clear()  # noqa: SLF001 - 测试直接复位模块状态
    scheduler._ATTEMPTS.clear()  # noqa: SLF001
    scheduler._COOLDOWN_UNTIL.clear()  # noqa: SLF001


def _at(hour: int, minute: int) -> datetime:
    return datetime(2026, 11, 18, hour, minute)  # noqa: DTZ001 - 与应用内 naive 本地时间一致


def test_due_slot_shares_before_dawn() -> None:
    assert scheduler._due_slot(_at(0, 19)) is None
    assert scheduler._due_slot(_at(0, 20)) == "shares"
    scheduler._DONE["shares"] = "2026-11-18"
    assert scheduler._due_slot(_at(0, 25)) is None


def test_due_slot_close_then_late() -> None:
    scheduler._DONE["shares"] = "2026-11-18"
    assert scheduler._due_slot(_at(18, 29)) is None
    assert scheduler._due_slot(_at(19, 0)) == "close"
    scheduler._DONE["close"] = "2026-11-18"
    assert scheduler._due_slot(_at(19, 0)) is None
    assert scheduler._due_slot(_at(22, 30)) == "late"
    scheduler._DONE["late"] = "2026-11-18"
    assert scheduler._due_slot(_at(23, 0)) is None


def test_records_start_prefers_gap_before_first_missing() -> None:
    conn = get_conn()
    days = ["2025-01-02", "2025-01-03", "2025-01-06", "2025-01-07", "2025-01-08"]
    calendar_repo.replace_all(days)
    with conn:
        conn.executemany(
            "INSERT INTO fitted_daily_summary (signal_date, generated_at) VALUES (?, ?)",
            [(d, "x") for d in days[:-2]],
        )
    assert refresh_chain.records_start(conn, days, days[-1]) == days[-3]


def test_records_start_recomputes_tail_when_complete() -> None:
    conn = get_conn()
    days = ["2025-01-02", "2025-01-03", "2025-01-06", "2025-01-07", "2025-01-08"]
    calendar_repo.replace_all(days)
    with conn:
        conn.executemany(
            "INSERT INTO fitted_daily_summary (signal_date, generated_at) VALUES (?, ?)",
            [(d, "x") for d in days],
        )
    assert refresh_chain.records_start(conn, days, days[-1]) == days[-2]


def test_records_start_heals_days_missing_index_returns() -> None:
    conn = get_conn()
    days = ["2025-01-02", "2025-01-03", "2025-01-06", "2025-01-07", "2025-01-08"]
    calendar_repo.replace_all(days)
    with conn:
        conn.executemany(
            "INSERT INTO fitted_daily_summary (signal_date, next_signal, generated_at, index_returns_json)"
            " VALUES (?, ?, ?, ?)",
            [(d, days[i + 1] if i + 1 < len(days) else None, "x", "{}") for i, d in enumerate(days)],
        )
        conn.executemany(
            "INSERT INTO index_daily (code, date, close) VALUES ('000300', ?, 1.0)",
            [(d,) for d in days],
        )
    # 指数已落库但结算行是空指数收益 → 从最早那天重算(不只最近两天)
    assert refresh_chain.records_start(conn, days, days[-1]) == days[0]


def test_records_start_ignores_days_before_default() -> None:
    conn = get_conn()
    days = ["2014-12-30", "2014-12-31"]
    assert refresh_chain.records_start(conn, days, days[-1]) is None


def test_final_node_needs_rebuild_only_after_final_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """当天本身是换仓节点: 16:15 之后要用收盘终值重算, 之前是盘中快照不动。"""
    conn = get_conn()
    node = NODE_DAYS[-1]
    _seed_node(conn, node)

    monkeypatch.setattr(refresh_chain.raw_jobs, "final_bar_ready", lambda now=None: False)
    assert not refresh_chain._final_node_needs_rebuild(conn, NODE_DAYS, node)  # noqa: SLF001

    monkeypatch.setattr(refresh_chain.raw_jobs, "final_bar_ready", lambda now=None: True)
    assert refresh_chain._final_node_needs_rebuild(conn, NODE_DAYS, node)  # noqa: SLF001
    # 当天不是换仓节点: 节点在上一个换仓日, 与今天的K线无关
    assert not refresh_chain._final_node_needs_rebuild(conn, NODE_DAYS, NODE_DAYS[-2])  # noqa: SLF001


def test_node_to_complete_waits_for_node_day_shares() -> None:
    conn = get_conn()
    node = NODE_DAYS[-1]
    _seed_node(conn, node)
    _seed_shares(conn, NODE_DAYS[-2])

    # 节点日份额还没落地 → 预备目标先撑着, 不重算。
    assert refresh_chain.node_to_complete(conn, NODE_DAYS, node) is None

    _seed_shares(conn, node)

    assert refresh_chain.node_to_complete(conn, NODE_DAYS, node) == node


def test_node_to_complete_skips_complete_node() -> None:
    conn = get_conn()
    node = NODE_DAYS[-1]
    _seed_node(conn, node, complete=1)
    _seed_shares(conn, node)

    assert refresh_chain.node_to_complete(conn, NODE_DAYS, node) is None


def test_node_to_complete_ignores_non_latest_node() -> None:
    conn = get_conn()
    _seed_node(conn, NODE_DAYS[0])  # 库里只有更早的节点, 最新节点还没建
    _seed_shares(conn, NODE_DAYS[-1])

    assert refresh_chain.node_to_complete(conn, NODE_DAYS, NODE_DAYS[-1]) is None


def test_warm_screen_reports_and_swallows_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[tuple[str | None, str | None]] = []

    def boom(conn: sqlite3.Connection, signal: str | None = None) -> None:
        raise RuntimeError("冷算失败")

    monkeypatch.setattr(refresh_chain.cache, "warm", boom)
    refresh_chain._warm_screen(get_conn(), NODE_DAYS[-1], lambda s, d: events.append((s, d)))  # noqa: SLF001

    assert events[0] == ("screen", f"预热 {NODE_DAYS[-1]} 筛选快照")
    assert "预热失败" in (events[-1][1] or "")


def test_next_run_for_uses_calendar_and_share_weekend_rule() -> None:
    now = datetime(2026, 11, 20, 19, 0)  # noqa: DTZ001 - 与应用内 naive 本地时间一致
    calendar = ["2026-11-20", "2026-11-23", "2026-11-24"]
    assert scheduler.next_run_for("close", now, calendar) == "2026-11-23 18:30:00"
    assert scheduler.next_run_for("late", now, calendar) == "2026-11-20 22:30:00"
    friday_night = datetime(2026, 11, 20, 23, 0)  # noqa: DTZ001
    assert scheduler.next_run_for("late", friday_night, calendar) == "2026-11-23 22:30:00"
    # 份额链允许周六凌晨；周日跳过。
    assert scheduler.next_run_for("shares", now, calendar) == "2026-11-21 00:20:00"
    saturday = datetime(2026, 11, 21, 1, 0)  # noqa: DTZ001
    assert scheduler.next_run_for("shares", saturday, calendar) == "2026-11-23 00:20:00"


def test_tick_yields_to_running_bootstrap(monkeypatch: pytest.MonkeyPatch) -> None:
    """一键准备运行期间自动链让路; 结束后同一槽位仍会补跑。"""
    from pipelines.startup import bootstrap

    scheduler._DONE["shares"] = "2026-11-18"  # noqa: SLF001
    calls: list[str] = []

    def fake_chain(slot: str) -> dict:
        calls.append(slot)
        return {}

    monkeypatch.setattr(scheduler, "run_chain", fake_chain)
    monkeypatch.setattr(bootstrap, "status", lambda: {"state": "running"})

    scheduler._tick(_at(19, 0))

    assert calls == []

    monkeypatch.setattr(bootstrap, "status", lambda: {"state": "idle"})
    scheduler._tick(_at(19, 0))

    assert calls == ["close"]


def test_tick_skips_stale_slot_after_restart(monkeypatch: pytest.MonkeyPatch) -> None:
    """下午重启不应该补跑凌晨 00:20 份额链，否则会做一次无谓的全量重建。"""
    calls: list[str] = []

    def fake_chain(slot: str) -> dict:
        calls.append(slot)
        return {}

    monkeypatch.setattr(scheduler, "run_chain", fake_chain)

    scheduler._tick(_at(15, 57))

    assert calls == []
    assert scheduler._DONE["shares"] == "2026-11-18"


def test_tick_skips_close_chain_when_today_data_is_already_settled(monkeypatch: pytest.MonkeyPatch) -> None:
    """重启时若日K/指数/日记录/策略账本都已是当天，收盘链无需再跑。"""
    from domains.strategy import store as strategy_store

    conn = get_conn()
    today = "2026-11-18"
    with conn:
        conn.execute("INSERT OR REPLACE INTO etf_daily (date, code, close) VALUES (?, '510300', 1.0)", (today,))
        conn.execute("INSERT OR REPLACE INTO index_daily (date, code, close) VALUES (?, '000300', 4000)", (today,))
        conn.execute("INSERT OR REPLACE INTO fitted_daily_summary (signal_date) VALUES (?)", (today,))
    strategy_store.replace_state_daily(conn, "core", [{"date": today, "state": "normal"}])
    scheduler._DONE["shares"] = today
    calls: list[str] = []
    monkeypatch.setattr(scheduler, "run_chain", lambda slot: calls.append(slot) or {})
    monkeypatch.setattr(refresh_chain.raw_jobs, "final_bar_ready", lambda now=None: True)

    scheduler._tick(_at(19, 0))

    assert calls == []
    assert scheduler._DONE["close"] == today


def test_catchup_target_uses_previous_day_before_close() -> None:
    days = ["2026-11-16", "2026-11-17", "2026-11-18"]
    assert scheduler._catchup_target(datetime(2026, 11, 18, 9, 30), days) == "2026-11-17"  # noqa: DTZ001
    assert scheduler._catchup_target(datetime(2026, 11, 18, 18, 30), days) == "2026-11-18"  # noqa: DTZ001
    # 周末没有新交易日，目标仍是上一个交易日。
    assert scheduler._catchup_target(datetime(2026, 11, 21, 10, 0), days) == "2026-11-18"  # noqa: DTZ001


def test_needs_node_catchup_until_latest_daily_summary_exists() -> None:
    from domains.shared.db import get_conn

    days = ["2026-11-16", "2026-11-17", "2026-11-18"]
    calendar_repo.replace_all(days)
    now = datetime(2026, 11, 18, 9, 30)  # noqa: DTZ001
    assert scheduler._needs_node_catchup(now) is True
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO fitted_daily_summary (signal_date, generated_at) VALUES (?, ?)",
            ("2026-11-17", "x"),
        )
    assert scheduler._needs_node_catchup(now) is False


def test_chain_subprocess_relays_progress_and_result() -> None:
    from tests.chain_stub import fake_chain

    scheduler._STOP.clear()  # noqa: SLF001 - 测试直接准备模块状态
    scheduler._set(state="running", stage=None, detail=None)

    result = scheduler._chain_subprocess("shares", worker=fake_chain)

    assert result == {"slot": "shares", "ok": True}
    assert scheduler.status()["stage"] == "unit"
    assert scheduler.status()["detail"] == "slot=shares"


def test_chain_subprocess_propagates_chain_error() -> None:
    from tests.chain_stub import failing_chain

    scheduler._STOP.clear()  # noqa: SLF001
    with pytest.raises(RuntimeError, match="boom"):
        scheduler._chain_subprocess("close", worker=failing_chain)


def test_chain_subprocess_can_import_real_chain_modules() -> None:
    from tests.chain_stub import scheduler_import_probe

    scheduler._STOP.clear()  # noqa: SLF001
    result = scheduler._chain_subprocess("shares", worker=scheduler_import_probe)

    assert result == {"slot": "shares", "imported": True}


def test_chain_subprocess_reports_startup_failure() -> None:
    from tests.chain_stub import dying_chain

    scheduler._STOP.clear()  # noqa: SLF001
    with pytest.raises(scheduler.ChainStartupError):
        scheduler._chain_subprocess("shares", worker=dying_chain)


def test_chain_warms_defense_preview_after_subprocess(monkeypatch) -> None:
    warmed: list[bool] = []
    monkeypatch.setattr(scheduler, "_chain_subprocess", lambda slot: {"slot": slot})
    monkeypatch.setattr(scheduler, "_warm_api_defense_preview", lambda: warmed.append(True))

    assert scheduler._chain("shares") == {"slot": "shares"}
    assert warmed == [True]


def test_chain_falls_back_to_inprocess_when_spawn_unavailable(monkeypatch) -> None:
    scheduler._STOP.clear()  # noqa: SLF001
    monkeypatch.setattr(
        scheduler.multiprocessing,
        "get_context",
        lambda method: (_ for _ in ()).throw(OSError(f"spawn disabled: {method}")),
    )
    monkeypatch.setattr(scheduler, "_chain_inprocess", lambda slot: {"fallback": slot})

    assert scheduler._chain("shares") == {"fallback": "shares"}


def test_core_stale_node_returns_first_missing_node() -> None:
    """有缺口时从最早的缺失节点开始增量重算，而不是只看最新节点。"""
    conn = get_conn()
    calendar_repo.replace_all(NODE_DAYS)
    _seed_node(conn, node=NODE_DAYS[0])
    with conn:
        conn.execute(
            "INSERT INTO etf_daily (date, code, close, volume) VALUES (?, '510300', 1.0, 1000)",
            (NODE_DAYS[-1],),
        )

    # 锚点网格下 NODE_DAYS 里只有 01-05 / 01-12 两个节点，01-12 缺失。
    assert refresh_chain._core_stale_node(conn, NODE_DAYS, NODE_DAYS[-1]) == NODE_DAYS[-1]  # noqa: SLF001


def test_core_stale_node_ignores_empty_anchor() -> None:
    """2015-01-05 是网格锚点，重建只产出 01-12 起；锚点缺失不能触发每晚全量重算。"""
    conn = get_conn()
    _seed_node(
        conn,
        node=NODE_DAYS[-1],
        complete=1,
        rule_version=refresh_chain.core_backfill.RULE_VERSION,  # noqa: SLF001
    )
    with conn:
        conn.execute(
            "INSERT INTO etf_daily (date, code, close, volume) VALUES (?, '510300', 1.0, 1000)",
            (NODE_DAYS[-1],),
        )

    assert refresh_chain._core_stale_node(conn, NODE_DAYS, NODE_DAYS[-1]) is None  # noqa: SLF001


def test_refresh_strategy_layer_passes_since(monkeypatch: pytest.MonkeyPatch) -> None:
    conn = get_conn()
    calls: dict[str, object] = {}

    def fake_sync(conn, macro=None, since=None):
        calls.update({"macro": macro, "since": since})
        return {}

    monkeypatch.setattr(refresh_chain.strategy_sync, "sync_all", fake_sync)
    monkeypatch.setattr(refresh_chain.macro_snapshot, "materialize_latest", lambda *args, **kwargs: None)
    monkeypatch.setattr(refresh_chain.defense, "warm_async", lambda *args, **kwargs: None)

    refresh_chain._refresh_strategy_layer(  # noqa: SLF001
        conn, lambda stage, detail: None, macro={"rows": 1}, since="2026-01-05"
    )

    assert calls == {"macro": {"rows": 1}, "since": "2026-01-05"}
