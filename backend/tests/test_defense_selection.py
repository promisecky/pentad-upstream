"""防御候选的相关性去重口径。"""

from __future__ import annotations

import pandas as pd
import pytest

from domains.strategy import defense


def test_build_cache_invalidates_when_latest_bar_count_grows(monkeypatch: pytest.MonkeyPatch) -> None:
    """盘中先落 10 根、收盘补到 1700 根时, 不能继续复用 10 只候选的旧篮子。"""
    from domains.shared.db import get_conn

    conn = get_conn()
    with conn:
        conn.execute("INSERT INTO etf_daily (date, code, close) VALUES ('2026-12-10', '510300', 1.0)")
    calls: list[int] = []

    def fake_build(conn: object) -> dict:
        calls.append(1)
        return {"as_of": "2026-12-10"}

    monkeypatch.setattr(defense, "build", fake_build)
    defense.clear_cache()
    try:
        defense.build_cached(conn)
        defense.build_cached(conn)
        assert len(calls) == 1

        with conn:
            conn.execute("INSERT INTO etf_daily (date, code, close) VALUES ('2026-12-10', '510500', 1.0)")
        defense.build_cached(conn)
        assert len(calls) == 2
    finally:
        defense.clear_cache()


def test_liquidity_cutoff_is_a_lower_cross_sectional_quantile() -> None:
    """防御相对流动性门槛：偶数个取较低一侧中位数，避免中位数本身被剔除。"""
    values = [1.0, 2.0, 3.0, 4.0]
    assert defense._liquidity_cutoff(values, 0.25) == 1.0  # noqa: SLF001
    assert defense._liquidity_cutoff(values, 0.50) == 2.0  # noqa: SLF001
    assert defense._liquidity_cutoff(values, 0.75) == 3.0  # noqa: SLF001
    assert defense._liquidity_cutoff([], 0.5) == 0.0  # noqa: SLF001


def test_max_corr_treats_negative_correlation_as_diversification() -> None:
    """负相关是分散，不是重复；只有正相关 >0.8 才应跳过。"""
    history = pd.DataFrame(
        {
            "A": [0.01 if i % 2 else -0.01 for i in range(80)],
            "B": [-0.01 if i % 2 else 0.01 for i in range(80)],
            "C": ([0.01, 0.01, -0.01, -0.01] * 20),
            "D": [0.01 if i % 2 else -0.01 for i in range(80)],
        }
    )

    # 负相关没有正相关对手，按 0 处理，不应触发 >0.8 的跳过。
    value, with_code = defense._max_corr_with(history, "B", ["A"])  # noqa: SLF001
    assert value == 0.0
    assert with_code is None
    value, _ = defense._max_corr_with(history, "C", ["A"])  # noqa: SLF001
    assert value < 0.8

    # 正相关仍要能指出和谁相关。
    value, with_code = defense._max_corr_with(history, "D", ["A"])  # noqa: SLF001
    assert value == pytest.approx(1.0)
    assert with_code == "A"
