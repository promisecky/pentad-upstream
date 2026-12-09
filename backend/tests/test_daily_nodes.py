"""换仓节点列表/明细/持仓时间线: 决策日收盘买卖、节点收益与持有区间。"""

from __future__ import annotations

import sqlite3

import pytest

from domains.scoring.core import store as core_store
from legacy.dailypick import nodes

DAYS = ["2024-01-02", "2024-01-09", "2024-01-16", "2024-01-23"]
# (开盘, 收盘): 正式口径按收盘结算, 开盘价保留用于验证没有误用次日开盘。
PRICES = {
    "510300": [(0.98, 1.00), (1.05, 1.10), (1.15, 1.21), (1.30, 1.331)],
    "510500": [(2.05, 2.00), (1.88, 1.90), (1.80, 1.90), (1.90, 1.90)],
    "159915": [(2.90, 3.00), (3.00, 3.00), (3.25, 3.30), (3.30, 3.30)],
}
GENERATED_AT = "2024-01-01 00:00:00"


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
            "generated_at": GENERATED_AT,
            "rule_version": "attack-v1",
            "scored": len(picks),
            "min_aum_yi": 2.0,
        },
        picks,
    )


def _seed(conn: sqlite3.Connection) -> None:
    core_store.ensure_schema(conn)
    with conn:
        conn.executemany("INSERT OR REPLACE INTO trade_calendar (date) VALUES (?)", [(d,) for d in DAYS])
        for code, bars in PRICES.items():
            conn.executemany(
                "INSERT OR REPLACE INTO etf_daily (date, code, open, close, volume) VALUES (?, ?, ?, ?, ?)",
                [(day, code, o, c, 1_000_000) for day, (o, c) in zip(DAYS, bars)],
            )
    _node(conn, 0, [_pick("510300", 1, "buy"), _pick("510500", 2, "buy")])
    _node(conn, 1, [_pick("510300", 1, "hold"), _pick("159915", 2, "buy"), _pick("510500", 9, "sell", 9)])
    _node(conn, 2, [_pick("510300", 1, "hold"), _pick("159915", 2, "hold")])


def test_list_nodes_counts_and_returns() -> None:
    from domains.shared.db import get_conn

    conn = get_conn()
    _seed(conn)

    rows = nodes.list_nodes(conn)

    assert [r["signal_date"] for r in rows] == DAYS[:3]
    assert [p["code"] for p in rows[0]["holdings"]] == ["510300", "510500"]
    assert rows[0]["counts"] == {"hold": 0, "buy": 2, "sell": 0}
    assert rows[1]["counts"] == {"hold": 1, "buy": 1, "sell": 1}
    # 首个节点全是决策日收盘买入: 从节点收盘起算。
    assert rows[0]["return"] == pytest.approx((1.10 / 1.00 - 1 + 1.90 / 2.00 - 1) / 2, abs=1e-6)
    # 第二个节点: 持有和新买入都从节点收盘起算, 卖出的仓位不承担后续收益。
    assert rows[1]["return"] == pytest.approx((1.21 / 1.10 - 1 + 3.30 / 3.00 - 1) / 2, abs=1e-6)
    assert rows[2]["return"] == pytest.approx((1.331 / 1.21 - 1 + 0.0) / 2, abs=1e-6)


def test_list_nodes_benchmarks_use_top10_and_hs300() -> None:
    from domains.shared.db import get_conn

    conn = get_conn()
    _seed(conn)
    with conn:
        # 排名 11 的标的翻倍: 它只该出现在评分榜, 不能混进前 10 名的对照收益。
        conn.executemany(
            "INSERT OR REPLACE INTO etf_daily (date, code, open, close, volume) VALUES (?, ?, ?, ?, ?)",
            [(day, "512000", 1.0, close, 1_000_000) for day, close in zip(DAYS, [1.0, 2.0, 2.0, 2.0])],
        )
        # 指数比行情晚一天发布: 末节点只有 ETF 行情, 沪深300 必须留空而不是沿用前值。
        conn.executemany(
            "INSERT OR REPLACE INTO index_daily (date, code, close) VALUES (?, '000300', ?)",
            list(zip(DAYS[:3], [4000.0, 4040.0, 4120.0])),
        )
    _node(conn, 0, [_pick("510300", 1, "buy"), _pick("510500", 2, "buy"), _pick("512000", 11, "rank")])

    rows = nodes.list_nodes(conn)

    assert rows[0]["top10_return"] == pytest.approx(((1.10 / 1.00 - 1) + (1.90 / 2.00 - 1)) / 2, abs=1e-6)
    assert rows[1]["top10_return"] == pytest.approx(
        ((1.21 / 1.10 - 1) + (3.30 / 3.00 - 1) + (1.90 / 1.90 - 1)) / 3, abs=1e-6
    )
    assert rows[0]["hs300_return"] == pytest.approx(4040.0 / 4000.0 - 1, abs=1e-6)
    assert rows[1]["hs300_return"] == pytest.approx(4120.0 / 4040.0 - 1, abs=1e-6)
    # 节点 2 的区间终点是 DAYS[3]: ETF 有价, 指数没有 → 只有指数那一列空着。
    assert rows[2]["top10_return"] == pytest.approx(((1.331 / 1.21 - 1) + 0.0) / 2, abs=1e-6)
    assert rows[2]["hs300_return"] is None


def test_detail_latest_node_marks_to_latest_close() -> None:
    """最新节点还没有下一节点：也要给出持有中的“本段至今”收益，而不是留空。"""
    from domains.shared.db import get_conn

    conn = get_conn()
    _seed(conn)
    mark_day = "2024-01-30"
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO etf_daily (date, code, open, close, volume) VALUES (?, ?, ?, ?, ?)",
            [
                (mark_day, "510300", 1.35, 1.40, 1_000_000),
                (mark_day, "159915", 3.20, 3.20, 1_000_000),
            ],
        )
        core_store.replace_node(
            conn,
            {
                "signal_date": DAYS[3],
                "next_rebalance": "2024-02-06",
                "generated_at": GENERATED_AT,
                "rule_version": "attack-v1",
                "scored": 2,
                "min_aum_yi": 2.0,
            },
            [_pick("510300", 1, "hold"), _pick("159915", 2, "hold")],
        )

    data = nodes.detail(conn, DAYS[3])

    assert data["ongoing"] is True
    assert data["as_of"] == mark_day
    by_code = {p["code"]: p for p in data["holdings"]}
    assert by_code["510300"]["return"] == pytest.approx(1.40 / 1.331 - 1)
    assert by_code["159915"]["return"] == pytest.approx(3.20 / 3.30 - 1)
    assert by_code["510300"]["exit_date"] is None
    assert by_code["510300"]["mark_date"] == mark_day
    assert data["return"] == pytest.approx(((1.40 / 1.331 - 1) + (3.20 / 3.30 - 1)) / 2, abs=1e-6)


def test_timeline_merges_contiguous_holding() -> None:
    from domains.shared.db import get_conn

    conn = get_conn()
    _seed(conn)

    spells = {(s["code"], s["entry"]): s for s in nodes.timeline(conn)}

    assert set(spells) == {("510300", DAYS[0]), ("510500", DAYS[0]), ("159915", DAYS[1])}
    open_spell = spells[("510300", DAYS[0])]
    assert open_spell["holding"] is True
    assert open_spell["exit"] is None
    assert open_spell["nodes"] == 3
    assert open_spell["return"] is None
    assert open_spell["last_rank"] == 1
    assert open_spell["entry_price"] == pytest.approx(1.00)  # 节点日收盘买入

    sold = spells[("510500", DAYS[0])]
    assert sold["exit"] == DAYS[1]
    assert sold["nodes"] == 1
    assert sold["entry_price"] == pytest.approx(2.00)
    assert sold["exit_price"] == pytest.approx(1.90)  # 决策日收盘卖出
    assert sold["return"] == pytest.approx(1.90 / 2.00 - 1)

    late = spells[("159915", DAYS[1])]
    assert late["holding"] is True
    assert late["entry_rank"] == 2
    assert late["entry_price"] == pytest.approx(3.00)


def test_detail_enriches_prices_and_rejects_non_node() -> None:
    from domains.shared.db import get_conn

    conn = get_conn()
    _seed(conn)

    data = nodes.detail(conn, DAYS[1])

    assert data["return"] == pytest.approx((1.21 / 1.10 - 1 + 3.30 / 3.00 - 1) / 2, abs=1e-6)
    holdings = {p["code"]: p for p in data["holdings"]}
    assert holdings["510300"]["price"] == pytest.approx(1.10)
    assert holdings["510300"]["next_price"] == pytest.approx(1.21)
    assert holdings["510300"]["return"] == pytest.approx(0.1)
    assert "theme" in holdings["510300"]
    assert holdings["159915"]["sell_at"] is None
    assert holdings["159915"]["entry_price"] == pytest.approx(3.00)
    assert holdings["159915"]["return"] == pytest.approx(3.30 / 3.00 - 1)
    sells = {p["code"]: p for p in data["sells"]}
    assert sells["510500"]["sell_at"] == "close"
    assert sells["510500"]["price"] == pytest.approx(1.90)
    assert sells["510500"]["next_price"] is None
    assert sells["510500"]["return"] == pytest.approx(0.0)

    # 上一节点的持仓在下一节点收盘卖出: 明细用下一节点收盘价, 不是次日开盘。
    first = {p["code"]: p for p in nodes.detail(conn, DAYS[0])["holdings"]}
    assert first["510500"]["next_price"] == pytest.approx(1.90)
    assert first["510500"]["return"] == pytest.approx(1.90 / 2.00 - 1)
    assert first["510300"]["next_price"] == pytest.approx(1.10)
    assert first["510300"]["return"] == pytest.approx(1.10 / 1.00 - 1)

    with pytest.raises(ValueError):
        nodes.detail(conn, "2024-01-05")


def test_detail_supports_midweek_override() -> None:
    """周中防御强换日不是 5 日节点，但 core 明细仍要能展开。"""
    from domains.shared.db import get_conn

    conn = get_conn()
    _seed(conn)
    with conn:
        core_store.replace_override(
            conn,
            {
                "signal_date": "2024-01-04",
                "trigger_date": "2024-01-04",
                "effective_date": "2024-01-05",
                "next_rebalance": DAYS[1],
                "reason": "defense_exclusion=2024-01-04",
                "defense_basket": {"510500": 0.4},
                "candidates": ["510500"],
                "excluded": ["510500"],
                "target": {"159915": 1.0},
                "rule_version": "attack-v1",
                "generated_at": GENERATED_AT,
            },
            [_pick("159915", 2, "buy"), _pick("510500", 9, "sell")],
        )

    data = nodes.detail(conn, "2024-01-04")

    assert data["override"] is True
    assert data["scored"] is None
    assert data["reason"] == "defense_exclusion=2024-01-04"
    assert [p["code"] for p in data["holdings"]] == ["159915"]
    assert data["rank_end_date"] == DAYS[1]


def test_detail_adds_nav_and_next_node_rank() -> None:
    """节点明细要看得到这一段净值起点/终点，以及评分前 20 在下一节点的名次。"""
    from domains.shared.db import get_conn
    from domains.strategy import store as strategy_store

    conn = get_conn()
    _seed(conn)
    strategy_store.ensure_schema(conn)
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO strategy_nav (strategy_id, date, nav) VALUES (?, ?, ?)",
            [
                ("core", DAYS[0], 1.00),
                ("core", DAYS[1], 1.10),
                ("gated", DAYS[0], 2.00),
                ("gated", DAYS[1], 2.00),
                ("defense", DAYS[0], 3.00),
                ("defense", DAYS[1], 2.97),
            ],
        )
        _node(
            conn,
            0,
            [
                _pick("510300", 1, "buy"),
                _pick("510500", 2, "buy"),
                _pick("159915", 3, "rank"),
            ],
        )

    data = nodes.detail(conn, DAYS[0])

    assert data["nav"]["core"]["start"] == pytest.approx(1.00)
    assert data["nav"]["core"]["end"] == pytest.approx(1.10)
    assert data["nav"]["core"]["return"] == pytest.approx(0.10)
    assert data["nav"]["gated"]["return"] == pytest.approx(0.0)
    assert data["nav"]["defense"]["return"] == pytest.approx(2.97 / 3.00 - 1)
    assert data["top10_return"] == pytest.approx(((1.10 / 1.00 - 1) + (1.90 / 2.00 - 1) + (3.00 / 3.00 - 1)) / 3)

    by_code = {p["code"]: p for p in data["holdings"] + data["ranked"]}
    assert by_code["510300"]["rank_end"] == 1
    assert by_code["510300"]["rank_delta"] == 0
    assert by_code["510500"]["rank_end"] == 9
    assert by_code["510500"]["rank_delta"] == -7
    assert by_code["159915"]["rank_status"] == "in"
    assert by_code["159915"]["rank_end"] == 2
    assert by_code["159915"]["rank_delta"] == 1
    assert by_code["159915"]["period_return"] == pytest.approx(3.00 / 3.00 - 1)
    assert by_code["159915"]["end_price"] == pytest.approx(3.00)
    assert by_code["159915"]["end_date"] == DAYS[1]
