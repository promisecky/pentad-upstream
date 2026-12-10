"""筛选漏斗与全量排名: 每一级剔除原因、阶段归属与评分明细。"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

import pytest

from domains.scoring import features
from domains.scoring.core import store as core_store
from domains.shared.db import get_conn
from legacy.daily_review import store
from pages.strategy.today.screen import cache, rank
from pipelines.build import daily_records as build


@pytest.fixture(autouse=True)
def _clear_screen_cache() -> None:
    rank._cache.clear()


def _weekdays(n: int) -> list[str]:
    days: list[str] = []
    cur = date(2024, 1, 1)
    while len(days) < n:
        if cur.weekday() < 5:
            days.append(cur.isoformat())
        cur += timedelta(days=1)
    return days


def _seed(conn: sqlite3.Connection) -> list[str]:
    """8 只标的覆盖漏斗每一级: 通过/规模不足/无份额/停牌/次新/港股/债券。"""
    days = _weekdays(80)
    etfs = [
        ("510300", "沪深300ETF测试", features.DOMESTIC_EQUITY),
        ("510500", "中证500ETF测试", features.DOMESTIC_EQUITY),
        ("512999", "小规模ETF测试", features.DOMESTIC_EQUITY),
        ("513999", "无份额ETF测试", features.DOMESTIC_EQUITY),
        ("512888", "停牌ETF测试", features.DOMESTIC_EQUITY),
        ("159920", "恒生ETF测试", features.DOMESTIC_EQUITY),
        ("511010", "国债ETF测试", "债券型-长债"),
        ("513888", "次新ETF测试", features.DOMESTIC_EQUITY),
    ]
    closes = {
        "510300": lambda i: 100 * (1.003**i),
        "510500": lambda i: 100 * (0.998**i),
        "512999": lambda i: 100 * (1 + 0.001 * i),
        "513999": lambda i: 100 * (1 + 0.0005 * i),
        "512888": lambda i: 100.0,
        "159920": lambda i: 100.0,
        "511010": lambda i: 100.0,
        "513888": lambda i: 50.0,
    }
    shares = {"510300": lambda i: 10 + i * 0.02, "510500": lambda i: 10.0, "512999": lambda i: 0.01}
    with conn:
        conn.executemany("INSERT INTO etfs (code, name, fund_type) VALUES (?, ?, ?)", etfs)
        conn.executemany("INSERT INTO trade_calendar (date) VALUES (?)", [(d,) for d in days])
        for i, day in enumerate(days):
            for code, close in closes.items():
                if code == "512888" and i == len(days) - 1:
                    continue  # 信号日停牌
                if code == "513888" and i < len(days) - 30:
                    continue  # 次新, 历史不足 62 根
                conn.execute(
                    "INSERT INTO etf_daily (date, code, close, volume) VALUES (?, ?, ?, ?)",
                    (day, code, close(i), 1_000_000),
                )
            for code, value in shares.items():
                conn.execute(
                    "INSERT INTO etf_shares (date, code, shares_yi) VALUES (?, ?, ?)",
                    (day, code, value(i)),
                )
            conn.execute(
                "INSERT INTO index_daily (date, code, close) VALUES (?, ?, ?)",
                (day, "000300", 100 * (1.001**i)),
            )
    return days


def _seed_node(conn: sqlite3.Connection, day: str, held: list[str]) -> None:
    """信号日的换仓节点: held 里的名字落在缓冲带持仓, 其余只进评分榜。"""
    core_store.ensure_schema(conn)
    picks = [
        {
            "code": code,
            "name": code,
            "core_rank": rank,
            "core_score": 1.0 - rank * 0.1,
            "held": code in held,
            "action": "hold" if code in held else "rank",
        }
        for rank, code in enumerate(["510300", "510500"], 1)
    ]
    core_store.replace_node(
        conn,
        {
            "signal_date": day,
            "next_rebalance": None,
            "generated_at": "2024-01-01 00:00:00",
            "rule_version": "attack-v1",
            "scored": 2,
            "min_aum_yi": features.DEFAULT_MIN_AUM_YI,
        },
        picks,
    )


def test_funnel_counts_each_stage() -> None:
    conn = get_conn()
    days = _seed(conn)
    _seed_node(conn, days[-1], ["510300"])

    data = rank.build(conn, days[-1])

    assert data["available"] is True
    counts = {stage["key"]: stage["count"] for stage in data["funnel"]}
    assert counts == {
        "etfs": 8,
        "equity": 7,
        "a_share": 6,
        "with_bar": 5,
        "history": 4,
        "shares": 3,
        "aum": 2,
        "liquidity": 2,
        "core_pool": 2,
        "core_hold": 1,
    }
    sequence = [stage["count"] for stage in data["funnel"]]
    assert sequence == sorted(sequence, reverse=True)  # 漏斗只减不增
    assert [stage["key"] for stage in data["funnel"]][0] == "etfs"


def test_rows_attribute_each_drop_stage() -> None:
    conn = get_conn()
    days = _seed(conn)
    _seed_node(conn, days[-1], ["510300"])

    data = rank.build(conn, days[-1])
    rows = {row["code"]: row for row in data["rows"]}

    assert rows["511010"]["stage"] == "non_equity"
    assert rows["159920"]["stage"] == "hk"
    assert rows["512888"]["stage"] == "no_bar"
    assert rows["512888"]["last_bar"] == days[-2]
    assert rows["513888"]["stage"] == "short_history"
    assert rows["513999"]["stage"] == "no_shares"
    assert rows["512999"]["stage"] == "small_aum"
    assert "reason" not in rows["512999"]
    assert rows["510500"]["stage"] == "core_pool"
    assert rows["510500"]["attack_rank"] is not None
    assert rows["510300"]["stage"] == "core_hold"
    assert rows["510300"]["attack_score"] is not None
    assert data["node_date"] == days[-1]  # 节点涨跌基准: 节点日收盘
    assert rows["510300"]["node_close"] == pytest.approx(100 * (1.003 ** (len(days) - 1)))


def test_ranking_and_codes_match_picks() -> None:
    conn = get_conn()
    days = _seed(conn)
    _seed_node(conn, days[-1], ["510300"])

    data = rank.build(conn, days[-1])
    rows = {row["code"]: row for row in data["rows"]}

    assert rows["510300"]["rank"] == 1
    assert rows["510500"]["rank"] == 2
    assert data["core_codes"] == ["510300"]
    assert data["baseline_codes"] == ["510300", "510500"]
    assert "reason" not in rows["510300"]
    assert rows["510300"]["reason_text"].startswith("策略")
    assert rows["510500"]["reason_text"].startswith("综合分")

    build.rebuild(conn, start_date=days[-1], end_date=days[-1])
    day = store.get_day(conn, days[-1])
    assert day is not None
    assert [p["code"] for p in day["picks"]["core"]] == data["core_codes"]
    assert [p["code"] for p in day["picks"]["baseline"]] == data["baseline_codes"]


def test_screen_preview_uses_backend_rebalance_rule() -> None:
    """下一节点预览必须由后端按缓冲带算出, 不能前端拿排名自己拼。"""
    conn = get_conn()
    days = _seed(conn)
    core_store.ensure_schema(conn)
    core_store.replace_node(
        conn,
        {
            "signal_date": days[-1],
            "next_rebalance": None,
            "generated_at": "2024-01-01 00:00:00",
            "rule_version": "attack-v1",
            "scored": 2,
            "min_aum_yi": features.DEFAULT_MIN_AUM_YI,
        },
        [
            {
                "code": "510300",
                "name": "沪深300ETF测试",
                "core_rank": 1,
                "core_score": 0.9,
                "held": False,
                "action": "rank",
            },
            {
                "code": "510500",
                "name": "中证500ETF测试",
                "core_rank": 2,
                "core_score": 0.8,
                "held": False,
                "action": "rank",
            },
            {
                "code": "512999",
                "name": "小规模ETF测试",
                "core_rank": 99,
                "core_score": 0.1,
                "held": True,
                "action": "hold",
            },
        ],
    )

    data = rank.build(conn, days[-1])

    assert [item["code"] for item in data["preview"]["buy"]] == ["510300", "510500"]
    assert data["preview"]["sell"] == [{"code": "512999", "name": "小规模ETF测试", "extra": "掉出排名"}]
    assert data["preview"]["note"] is None


def test_signal_day_without_bars_is_unavailable() -> None:
    conn = get_conn()
    _seed(conn)
    with conn:
        conn.execute("INSERT INTO trade_calendar (date) VALUES ('2024-04-29')")  # 交易日历有、行情无

    data = rank.build(conn, "2024-04-29")

    assert data["available"] is False
    assert "K 线" in data["reason"]
    assert all(row["stage"] in {"non_equity", "hk", "no_bar"} for row in data["rows"])


def test_non_trading_day_raises() -> None:
    conn = get_conn()
    _seed(conn)

    with pytest.raises(ValueError):
        rank.build(conn, "2024-01-06")


def _candidate(code: str, amount_yi: float) -> dict:
    return {
        "code": code,
        "fund_type": features.DOMESTIC_EQUITY,
        "aum_yi": 11.0,
        "name": f"测试ETF{code}",
        "amount_yi": amount_yi,
    }


def test_core_uses_relative_liquidity_median() -> None:
    """core 用当日候选池成交额中位数；绝对 0.5 亿只留给防御/旧口径调用。"""
    rows = [_candidate("A", 10.0), _candidate("B", 1.0), _candidate("C", 0.1), _candidate("D", 0.05)]

    assert {row["code"] for row in features.select_core_candidates(rows)} == {"A", "B", "C"}
    assert features.is_candidate(_candidate("516130", 0.095)) is False
    assert features.is_candidate(_candidate("516130", 0.901)) is True


def test_core_median_keeps_small_early_market_pool() -> None:
    """2016 年成交量整体很低：绝对 0.5 亿会只剩 0 只，中位数仍保留一半。"""
    rows = [_candidate("A", 0.020), _candidate("B", 0.010), _candidate("C", 0.005), _candidate("D", 0.004)]

    picked = features.select_core_candidates(rows)

    assert {row["code"] for row in picked} == {"A", "B", "C"}
    assert [row["code"] for row in rows if features.is_candidate(row)] == []


def test_prev_rank_compares_previous_trading_day() -> None:
    """排名变化 = 前一交易日排名 → 当日排名，不是买入节点排名。"""
    conn = get_conn()
    days = _seed(conn)
    prev_screen = cache.build_cached(conn, days[-2])
    prev_ranks = {
        row["code"]: row["attack_rank"]
        for row in prev_screen["rows"]
        if row["attack_rank"] is not None
    }

    data = cache.build_cached(conn, days[-1])

    assert data["prev_rank_available"] is True
    ranked = [row for row in data["rows"] if row["attack_rank"] is not None]
    assert ranked
    assert {row["code"]: row["prev_rank"] for row in ranked} == {
        code: prev_ranks.get(code) for code in (row["code"] for row in ranked)
    }
    assert any(row["prev_rank"] is not None for row in ranked)


def test_prev_rank_missing_snapshot_is_none() -> None:
    """前一交易日没有落盘快照时返回 None，不在读路径里触发一次全量计算。"""
    conn = get_conn()
    days = _seed(conn)

    data = rank.build(conn, days[-1])

    assert data["prev_rank_available"] is False
    ranked = [row for row in data["rows"] if row["attack_rank"] is not None]
    assert ranked
    assert all(row["prev_rank"] is None for row in ranked)
