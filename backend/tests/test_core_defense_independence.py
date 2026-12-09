"""core 与防御独立（v7）：防御触发/活跃不再改变 core 候选、目标或写 override。

口径：
- core 只按自己的 5 日节点、相对流动性和缓冲带运行；
- 防御触发日不产生 core 决策，不写 override；
- 防御排名即使与 core 持仓重叠，也不从 core 候选/目标中剔除；
- 时点纪律仍只用严格早于信号日的份额。
"""

from __future__ import annotations

import math
from datetime import date, timedelta

from domains.scoring import features
from domains.scoring.core import data as core_data
from domains.scoring.core import decisions as core_decisions
from domains.scoring.core import rebalance
from domains.scoring.core import store as core_store
from domains.shared.db import get_conn
from pipelines.build import core_nodes as core_backfill

START = date(2021, 8, 2)


def _weekdays(start: date, n: int) -> list[str]:
    days: list[str] = []
    cur = start
    while len(days) < n:
        if cur.weekday() < 5:
            days.append(cur.isoformat())
        cur += timedelta(days=1)
    return days


def _seed(conn, days: list[str], n_etfs: int = 25) -> list[str]:
    """走势分化的 ETF 池：漂移拉开截面、正弦制造短期反转，保证排名会变。"""
    codes = [f"51{i:04d}" for i in range(n_etfs)]
    with conn:
        conn.executemany(
            "INSERT INTO etfs (code, name, fund_type) VALUES (?, ?, ?)",
            [(code, f"测试ETF{i}", features.DOMESTIC_EQUITY) for i, code in enumerate(codes)],
        )
        conn.executemany("INSERT INTO trade_calendar (date) VALUES (?)", [(d,) for d in days])
        for i, day in enumerate(days):
            for k, code in enumerate(codes):
                drift = -0.002 + 0.00016 * k
                close = 100 * math.exp(drift * i) * (1 + 0.08 * math.sin(i / 6 + k))
                conn.execute(
                    "INSERT INTO etf_daily (date, code, close, volume) VALUES (?, ?, ?, ?)",
                    (day, code, round(close, 4), 1_000_000 + 1_000 * k),
                )
                conn.execute(
                    "INSERT INTO etf_shares (date, code, shares_yi) VALUES (?, ?, ?)",
                    (day, code, 10 + 0.02 * ((k * 7) % 5) * i / len(days)),
                )
            conn.execute(
                "INSERT INTO index_daily (date, code, close) VALUES (?, ?, ?)",
                (day, "000300", round(100 * (1 + 0.0005 * i), 4)),
            )
    return codes


def _seed_days(conn, n: int = 160) -> list[str]:
    days = _weekdays(START, n)
    _seed(conn, days)
    return days


def _risk(conn, day: str) -> None:
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO fact_macro_daily "
            "(signal_date, hs300_close, hs300_ma250, hs300_below_ma250, breadth60, breadth_threshold, risk_condition) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (day, 3800.0, 3900.0, 1, 0.20, 0.30, 1),
        )


def _fixed_basket(codes: set[str]):
    """固定权益篮子 + 国债；国债不参与 core 排除。"""
    weights = {code: round(0.4 / max(len(codes), 1), 8) for code in codes}
    weights["511010"] = 0.6

    def fn(conn, day):  # noqa: ANN001 - 测试用 BasketFn
        return dict(weights), {}

    return fn


def _pool_basket(codes: set[str], pool: set[str]):
    """权益篮子 + 防御候选池：候选池比 3 只实际持仓更宽，是 core 的排除集。"""
    base = _fixed_basket(codes)

    def fn(conn, day):  # noqa: ANN001 - 测试用 BasketFn
        target, _ = base(conn, day)
        ranking = [
            {"code": code, "rank": index + 1, "score": 0.9 - index * 0.01}
            for index, code in enumerate(sorted(pool))
        ]
        return target, {"ranking": ranking}

    return fn


def _ranked(conn, day: str, end: str, exclude: set[str] | None = None) -> list[dict]:
    ctx = core_data.load_context(conn, day, load_end=end)
    return core_data.score_signal(
        ctx, day, features.DEFAULT_MIN_AUM_YI, shares_before=True, exclude=exclude
    )


def _first_scored_index(conn, days: list[str]) -> int:
    """fixture 需要约 70 个交易日才能凑满评分窗口；更早的节点回填会跳过。"""
    for index, day in enumerate(days):
        if _ranked(conn, day, days[-1]):
            return index
    raise AssertionError("fixture 交易日不足, 无法产生评分")


def _markers(conn, days: list[str]) -> tuple[str, str, str]:
    """首个可评分节点、紧随其后的非节点触发日、再下一个节点（恢复日）。"""
    index = _first_scored_index(conn, days)
    node = (index + 4) // 5 * 5
    return days[node], days[node + 1], days[node + 5]


def _node_holdings(conn, day: str, end: str) -> list[str]:
    """首个可评分节点从空仓开始, 其目标即触发日前的 core 持仓。"""
    return rebalance.rebalance([], [row["code"] for row in _ranked(conn, day, end)])







def test_core_target_is_independent_of_defense_ranking() -> None:
    conn = get_conn()
    days = _seed_days(conn)
    node, trigger, next_node = _markers(conn, days)
    held = _node_holdings(conn, node, days[-1])
    pool = set(held[:2])
    _risk(conn, trigger)

    core_backfill.rebuild(conn, end=days[-1], basket_fn=_pool_basket(set(), pool))

    ranked_next = [row["code"] for row in _ranked(conn, next_node, days[-1])]
    expected = set(rebalance.rebalance(held, ranked_next))
    detail = core_store.get_node(conn, next_node)
    assert detail is not None
    assert {pick["code"] for pick in detail["holdings"]} == expected
    assert core_store.list_overrides(conn) == []
    assert all(not pick["excluded"] for pick in detail["holdings"] + detail["sells"] + detail["ranked"])
    summaries = conn.execute("SELECT excluded_json FROM fitted_core_summary").fetchall()
    assert all(row["excluded_json"] in (None, "[]") for row in summaries)


def test_defense_trigger_writes_no_core_decision_or_override() -> None:
    conn = get_conn()
    days = _seed_days(conn)
    node, trigger, _ = _markers(conn, days)
    _risk(conn, trigger)

    core_backfill.rebuild(conn, end=days[-1], basket_fn=_pool_basket(set(), {_node_holdings(conn, node, days[-1])[0]}))

    assert trigger not in [row["signal_date"] for row in core_store.list_nodes(conn)]
    assert core_store.list_overrides(conn) == []
    decision = core_decisions.decision_at(conn, trigger)
    assert decision is not None
    assert decision["date"] == node
    assert decision["kind"] == "node"
