"""core 防御联动剔除：触发日强换、防御节点先剔除再缓冲、恢复买回、时点纪律。

口径：
- 防御触发日（非节点）只卖出重叠持仓，空位按 core_rank 顺延，目标保持 5 只等权；
- 防御活跃的 5 日节点先剔除篮子再走缓冲带，排名仍在前 15 的防御名也必须卖出；
- 恢复节点不排除上一篮子，core 可以买回；
- 触发日 == 节点时按节点处理，不写 override；
- 排名只用严格早于信号日的份额，触发日之后的行情/份额不能影响结果。
"""

from __future__ import annotations

import math
from datetime import date, timedelta

from data.store.database import get_conn
from ops import core_backfill
from services.scoring import features
from services.scoring.core import data as core_data
from services.scoring.core import decisions as core_decisions
from services.scoring.core import rebalance
from services.scoring.core import score as core
from services.scoring.core import store as core_store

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





def test_trigger_day_sells_overlap_and_fills_next_ranked() -> None:
    conn = get_conn()
    days = _seed_days(conn)
    node, trigger, _ = _markers(conn, days)
    held = _node_holdings(conn, node, days[-1])
    victim = held[0]
    _risk(conn, trigger)

    result = core_backfill.rebuild(conn, end=days[-1], basket_fn=_fixed_basket({victim}))

    assert result["overrides"] == 1
    overrides = core_store.list_overrides(conn)
    assert [row["signal_date"] for row in overrides] == [trigger]
    assert overrides[0]["reason"] == f"defense_exclusion={trigger}"
    assert overrides[0]["excluded"] == [victim]
    assert overrides[0]["target"] == {code: 0.2 for code in overrides[0]["target"]}

    detail = core_store.get_override(conn, trigger)
    target = {pick["code"] for pick in detail["holdings"]}
    assert len(target) == core.HOLD_TOP
    assert victim not in target

    ranked_trigger = [
        row["code"] for row in _ranked(conn, trigger, days[-1], exclude={victim})
    ]
    replacement = next(code for code in ranked_trigger if code not in held)
    assert replacement in target
    assert target == set(held) - {victim} | {replacement}
    assert detail["counts"] == {"hold": core.HOLD_TOP - 1, "buy": 1, "sell": 1}
    assert [(p["code"], p["action"], p["excluded"]) for p in detail["sells"]] == [(victim, "sell", 1)]

    # 合并决策：触发日成为当日最新 core 决策，节点网格不受污染。
    position = {day: i for i, day in enumerate(days)}
    decision = core_decisions.decision_at(conn, days[position[trigger] + 2])
    assert decision["date"] == trigger
    assert decision["kind"] == "defense_exclusion"
    assert decision["node_date"] == trigger
    assert set(decision["target"]) == target
    node_dates = [row["signal_date"] for row in core_store.list_nodes(conn)]
    assert trigger not in node_dates
    assert all(position[d] % core.REBALANCE_EVERY == 0 for d in node_dates)


def test_trigger_day_without_overlap_writes_nothing() -> None:
    conn = get_conn()
    days = _seed_days(conn)
    node, trigger, _ = _markers(conn, days)
    held = set(_node_holdings(conn, node, days[-1]))
    _risk(conn, trigger)
    outside = next(row["code"] for row in _ranked(conn, trigger, days[-1]) if row["code"] not in held)

    result = core_backfill.rebuild(conn, end=days[-1], basket_fn=_fixed_basket({outside}))

    assert result["overrides"] == 0
    assert core_store.list_overrides(conn) == []
    # 无重叠的触发日不是缺口：heal 不能把它当成缺失 override 反复重算。
    heal = core_backfill.heal_overrides(conn, end=days[-1], basket_fn=_fixed_basket({outside}))
    assert heal["healed"] == 0
    assert heal["missing"] == []
    # 无强换时节点仍是普通缓冲带结果。
    first = core_store.get_node(conn, node)
    assert {p["code"] for p in first["holdings"]} == held


def test_trigger_day_sells_two_overlaps_and_fills_two() -> None:
    conn = get_conn()
    days = _seed_days(conn)
    node, trigger, _ = _markers(conn, days)
    held = _node_holdings(conn, node, days[-1])
    victims = set(held[:2])
    _risk(conn, trigger)

    core_backfill.rebuild(conn, end=days[-1], basket_fn=_fixed_basket(victims))

    detail = core_store.get_override(conn, trigger)
    target = {pick["code"] for pick in detail["holdings"]}
    assert len(target) == core.HOLD_TOP
    assert not (target & victims)
    assert detail["counts"] == {"hold": core.HOLD_TOP - 2, "buy": 2, "sell": 2}
    assert set(detail["target"]) == target


def test_defense_active_node_excludes_basket_before_buffer() -> None:
    conn = get_conn()
    days = _seed_days(conn)
    node, _, next_node = _markers(conn, days)
    held = _node_holdings(conn, node, days[-1])
    basket_code = held[0]
    _risk(conn, next_node)

    core_backfill.rebuild(conn, end=days[-1], basket_fn=_fixed_basket({basket_code}))

    data = core_store.get_node(conn, next_node)
    assert data["excluded"] == [basket_code]
    assert data["exclusion_basis"] == "defense_candidates"
    assert basket_code not in {pick["code"] for pick in data["holdings"]}
    assert len(data["holdings"]) == core.HOLD_TOP
    # 触发日==节点：不写 override，全部由节点承担。
    assert core_store.list_overrides(conn) == []


def test_node_target_sells_low_ranked_defense_name_and_keeps_buffer_holding() -> None:
    held = ["S01", "S02"]
    ranked = ["S01"] + [f"S{i:02d}" for i in range(3, 15)] + ["S02"]
    target, excluded = core_backfill._node_target(held, ranked, {"S01"})

    assert excluded == ["S01"]
    assert "S01" not in target
    # 非防御持仓排名 14（缓冲带内）必须保留。
    assert "S02" in target
    assert len(target) == core.HOLD_TOP


def test_recovery_node_does_not_exclude_previous_basket() -> None:
    conn = get_conn()
    days = _seed_days(conn)
    node, trigger, recovery = _markers(conn, days)
    held = _node_holdings(conn, node, days[-1])
    victim = held[0]
    _risk(conn, trigger)

    core_backfill.rebuild(conn, end=days[-1], basket_fn=_fixed_basket({victim}))

    recovery_node = core_store.get_node(conn, recovery)
    assert recovery_node["excluded"] == []
    assert recovery_node["exclusion_basis"] is None
    assert len(recovery_node["holdings"]) == core.HOLD_TOP
    # 恢复节点用完整排名重选，防御刚卖出的标的可以买回。
    ranked = [row["code"] for row in _ranked(conn, recovery, days[-1])]
    override_target = [pick["code"] for pick in core_store.get_override(conn, trigger)["holdings"]]
    expected = rebalance.rebalance(override_target, ranked)
    assert {pick["code"] for pick in recovery_node["holdings"]} == set(expected)


def test_trigger_day_scoring_ignores_trigger_day_shares_and_later_data() -> None:
    conn = get_conn()
    days = _seed_days(conn)
    node, trigger, _ = _markers(conn, days)
    held = _node_holdings(conn, node, days[-1])
    victim = held[0]
    _risk(conn, trigger)
    basket = _fixed_basket({victim})
    core_backfill.rebuild(conn, end=days[-1], basket_fn=basket)
    before = core_store.get_override(conn, trigger)["target"]

    # 删掉/放大触发日份额（T 日份额收盘后才发布），强换目标不应变化。
    saved = [
        tuple(row)
        for row in conn.execute(
            "SELECT date, code, shares_yi FROM etf_shares WHERE date = ?", (trigger,)
        ).fetchall()
    ]
    with conn:
        conn.execute("DELETE FROM etf_shares WHERE date = ?", (trigger,))
    core_backfill.rebuild(conn, end=days[-1], basket_fn=basket)
    assert core_store.get_override(conn, trigger)["target"] == before

    with conn:
        conn.executemany("REPLACE INTO etf_shares (date, code, shares_yi) VALUES (?, ?, ?)", saved)
        conn.execute("UPDATE etf_shares SET shares_yi = shares_yi * 10 WHERE date = ?", (trigger,))
    core_backfill.rebuild(conn, end=days[-1], basket_fn=basket)
    assert core_store.get_override(conn, trigger)["target"] == before

    # 触发日之后追加更多行情也不能改变当日决策。
    position = {day: i for i, day in enumerate(days)}
    short_end = days[position[trigger] + 2]
    core_backfill.rebuild(conn, end=short_end, basket_fn=basket)
    assert core_store.get_override(conn, trigger)["target"] == before


def test_rebuild_is_idempotent_and_heal_overrides_is_quiet() -> None:
    conn = get_conn()
    days = _seed_days(conn)
    node, trigger, _ = _markers(conn, days)
    held = _node_holdings(conn, node, days[-1])
    _risk(conn, trigger)
    basket = _fixed_basket({held[0]})

    first = core_backfill.rebuild(conn, end=days[-1], basket_fn=basket)
    targets = {row["signal_date"]: row["target"] for row in core_store.list_overrides(conn)}
    picks = conn.execute("SELECT COUNT(*) FROM fitted_core_override_pick").fetchone()[0]

    second = core_backfill.rebuild(conn, end=days[-1], basket_fn=basket)

    assert second["overrides"] == first["overrides"] == 1
    assert {row["signal_date"]: row["target"] for row in core_store.list_overrides(conn)} == targets
    assert conn.execute("SELECT COUNT(*) FROM fitted_core_override_pick").fetchone()[0] == picks
    assert core_backfill.heal_overrides(conn, end=days[-1], basket_fn=basket)["healed"] == 0


def test_rule_version_change_forces_full_rebuild() -> None:
    conn = get_conn()
    days = _seed_days(conn)
    node, _, _ = _markers(conn, days)
    core_backfill.rebuild(conn, end=days[-1], basket_fn=_fixed_basket(set()))

    with conn:
        conn.execute("UPDATE fitted_core_summary SET rule_version='bogus' WHERE signal_date=?", (node,))

    result = core_backfill.rebuild(conn, start=node, end=days[-1], basket_fn=_fixed_basket(set()))

    assert result["start"] == node, "规则版本不一致必须从锚点全量重建"
    versions = {row["rule_version"] for row in core_store.list_nodes(conn)}
    assert versions == {core_backfill.RULE_VERSION}


def test_node_excludes_whole_pool_not_just_basket() -> None:
    """防御活跃节点要剔除当日全量候选，不只是防御实际持有的 3 只。"""
    conn = get_conn()
    days = _seed_days(conn)
    node, _, next_node = _markers(conn, days)
    held = _node_holdings(conn, node, days[-1])
    pool = {held[0], held[1]}
    _risk(conn, next_node)

    core_backfill.rebuild(conn, end=days[-1], basket_fn=_pool_basket(set(), pool))

    data = core_store.get_node(conn, next_node)
    assert data["excluded"] == sorted(pool)
    assert not ({pick["code"] for pick in data["holdings"]} & pool)
    assert len(data["holdings"]) == core.HOLD_TOP
    by_code = {
        pick["code"]: pick
        for pick in data["holdings"] + data["ranked"]
        if pick["action"] != "sell"
    }
    ranks = sorted(pick["core_rank"] for pick in by_code.values())
    assert ranks == list(range(1, len(ranks) + 1))


def test_rank_after_exclusion_is_contiguous() -> None:
    rows = [
        {"code": "A", "core_rank": 1, "core_score": 0.9},
        {"code": "B", "core_rank": 2, "core_score": 0.8},
        {"code": "C", "core_rank": 3, "core_score": 0.7},
    ]
    filtered = core_backfill._rank_after_exclusion(rows, {"B"})
    assert [row["code"] for row in filtered] == ["A", "C"]
    assert [row["core_rank"] for row in filtered] == [1, 2]


def test_trigger_day_excludes_pool_outside_basket() -> None:
    """触发日只要持有候选池内标的就强换，即使它不在防御 3 只持仓里。"""
    conn = get_conn()
    days = _seed_days(conn)
    node, trigger, _ = _markers(conn, days)
    held = _node_holdings(conn, node, days[-1])
    victim = held[0]
    pool = {victim}
    _risk(conn, trigger)

    # 权益篮子为空（只有国债），排除完全依赖候选池。
    core_backfill.rebuild(conn, end=days[-1], basket_fn=_pool_basket(set(), pool))

    detail = core_store.get_override(conn, trigger)
    assert detail is not None
    assert detail["candidates"] == sorted(pool)
    assert detail["excluded"] == [victim]
    target = {pick["code"] for pick in detail["holdings"]}
    assert victim not in target
    assert len(target) == core.HOLD_TOP
    # 候选池内的排名行与卖出行都要打标，页面据此提示“不可买入”。
    rows = detail["holdings"] + detail["sells"] + detail["ranked"]
    assert all(pick["excluded"] for pick in rows if pick["code"] in pool)
