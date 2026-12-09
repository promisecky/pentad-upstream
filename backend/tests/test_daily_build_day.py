"""build_day 的单日结算: 盘中缺份额仍能评分、节点日按决策日收盘结算。"""

from __future__ import annotations

import pytest

from domains.marketdata.kline import states as macd_states
from domains.scoring import features
from domains.shared.db import get_conn
from pipelines.build import daily_records as build
from tests.daily_seed import build_day, seed


def test_build_day_scores_without_same_day_shares() -> None:
    """盘中预选场景: 已合成今日价格 bar, 但份额只到昨日, 评分不能被份额切片拖成空池。"""
    conn = get_conn()
    days = seed(conn)
    today = "2024-04-30"  # 不在种子日历内, 模拟盘中新增交易日

    meta = features.load_meta(conn)
    raw = features.load_daily(conn, days[0], days[-1])
    today_bar = {"date": today, "close": 0.0, "volume": 1_000_000}
    daily = {code: [*bars, {**today_bar, "close": bars[-1]["close"] * 1.003}] for code, bars in raw.items()}
    daily_dates = {code: [b["date"] for b in bars] for code, bars in daily.items()}
    shares = features.load_shares(conn, days[0], days[-1])  # 今日份额未发布
    shares_dates = {code: [b["date"] for b in bars] for code, bars in shares.items()}
    bench = features.load_index(conn, days[0], days[-1]).get("000300", [])
    provider = macd_states.MacdStateProvider.from_bars(daily)
    held = [{"code": "510300", "core_rank": 1, "core_score": 0.8, "held": 1, "action": "hold"}]

    summary, picks = build.build_day(
        conn,
        today,
        None,
        meta,
        daily,
        daily_dates,
        shares,
        shares_dates,
        bench,
        [b["date"] for b in bench],
        provider,
        len(daily),
        features.DEFAULT_MIN_AUM_YI,
        held,
    )

    assert summary["scored"] == 2
    assert summary["shares_available"] == 2
    assert [p["code"] for p in picks if p["bucket"] == "core"] == ["510300"]  # 节点持仓桶
    assert summary["evaluation"].get("skipped")


def test_build_day_node_uses_close_to_close_for_all_holdings() -> None:
    """节点日收盘同时买卖：持有和当日新买入都从信号日收盘起算。"""
    conn = get_conn()
    days = seed(conn)
    held = [
        {"code": "510300", "name": "沪深300ETF测试", "core_rank": 1, "core_score": 0.8, "held": 1, "action": "hold"},
        {"code": "510500", "name": "中证500ETF测试", "core_rank": 2, "core_score": 0.1, "held": 1, "action": "buy"},
    ]
    signal, next_signal = days[-3], days[-2]

    summary, picks = build_day(conn, days, signal, next_signal, held)

    assert summary["evaluation"]["core_holdings"]["mean"] == pytest.approx((0.003 - 0.002) / 2, abs=1e-6)
    assert {p["code"]: p["next_return"] for p in picks if p["bucket"] == "core"} == {
        "510300": pytest.approx(0.003),
        "510500": pytest.approx(-0.002),
    }
