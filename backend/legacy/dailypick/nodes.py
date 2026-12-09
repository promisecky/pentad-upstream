"""进攻策略换仓节点与持仓时间线: 节点收益、买卖动作、每只标的的持有区间。

正式口径：节点日只用 T-1 份额计算排名和目标，决策日收盘同时完成卖出和买入；
持有中的仓位按决策日收盘→下一节点收盘计价。等权、不扣费用，与日度记录同口径。
节点列表另给两条对照基准: 评分前 10 名等权(看集中到 5 只是否划算)与沪深300 同区间
指数涨跌(看绝对收益里有多少是市场给的)，两者都不含交易成本。
时间线把连续持有合并成一段，买入价/卖出价用决策日收盘价。
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from domains.contracts import display_rule_version
from domains.scoring.core import store as core_store
from domains.scoring.descriptors import themes
from legacy.daily_review import attribution
from legacy.daily_review.execution import load_price_range, price_at

TOP_BENCH_N = 10  # 对照基准: 节点评分前 10 名等权持有, 用来衡量只买 5 只的取舍


def _top_codes(
    conn: sqlite3.Connection,
    start: str | None,
    end: str | None,
    n: int = TOP_BENCH_N,
) -> dict[str, list[str]]:
    """{节点日: 评分前 n 名}: 对照基准按节点当场排名取, 与持仓名单同一时点。"""
    sql = "SELECT signal_date, code FROM fitted_core_pick WHERE core_rank <= ?"
    params: list[Any] = [n]
    if start:
        sql += " AND signal_date >= ?"
        params.append(start)
    if end:
        sql += " AND signal_date <= ?"
        params.append(end)
    sql += " ORDER BY signal_date, core_rank"
    out: dict[str, list[str]] = {}
    for row in conn.execute(sql, params):
        out.setdefault(row["signal_date"], []).append(row["code"])
    return out


def _index_closes(conn: sqlite3.Connection, code: str, start: str, end: str) -> dict[str, float]:
    rows = conn.execute(
        "SELECT date, close FROM index_daily WHERE code = ? AND date BETWEEN ? AND ? AND close IS NOT NULL",
        (code, start, end),
    )
    return {r["date"]: float(r["close"]) for r in rows}


def _equal_weight(
    prices: dict[str, Any],
    codes: list[str],
    start: str | None,
    end: str | None,
) -> float | None:
    """收盘→收盘等权收益; 缺任一端的标的跳过, 一只都算不出就留空。"""
    returns = []
    for code in codes:
        p0, p1 = price_at(prices, code, start), price_at(prices, code, end)
        if p0 and p1:
            returns.append(p1 / p0 - 1)
    return sum(returns) / len(returns) if returns else None


def _next_node_signal(conn: sqlite3.Connection, signal: str) -> str | None:
    """下一个真正落库的节点; 网格节点被跳过时不能拿 next_rebalance 硬当结算日。"""
    row = conn.execute(
        "SELECT MIN(signal_date) FROM fitted_core_summary WHERE signal_date > ?",
        (signal,),
    ).fetchone()
    return row[0] if row else None


def _nav_at(conn: sqlite3.Connection, strategy_id: str, day: str | None) -> dict[str, Any] | None:
    """策略净值只看 <= day 的最后一个账本日; 表不存在/无记录时返回 None。"""
    if not day:
        return None
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='strategy_nav'"
    ).fetchone():
        return None
    row = conn.execute(
        "SELECT date, nav FROM strategy_nav WHERE strategy_id=? AND date<=? ORDER BY date DESC LIMIT 1",
        (strategy_id, day),
    ).fetchone()
    return {"date": row["date"], "value": float(row["nav"])} if row else None


def _nav_pair(conn: sqlite3.Connection, strategy_id: str, start: str, end: str | None) -> dict[str, Any]:
    left, right = _nav_at(conn, strategy_id, start), _nav_at(conn, strategy_id, end)
    return {
        "start": left["value"] if left else None,
        "end": right["value"] if right else None,
        "start_date": left["date"] if left else None,
        "end_date": right["date"] if right else None,
        "return": (
            right["value"] / left["value"] - 1
            if left and right and left["value"]
            else None
        ),
    }


def _index_at(conn: sqlite3.Connection, code: str, day: str | None) -> dict[str, Any] | None:
    if not day:
        return None
    row = conn.execute(
        "SELECT date, close FROM index_daily WHERE code=? AND date<=? AND close IS NOT NULL "
        "ORDER BY date DESC LIMIT 1",
        (code, day),
    ).fetchone()
    return {"date": row["date"], "value": float(row["close"])} if row else None


def _index_pair(conn: sqlite3.Connection, code: str, start: str, end: str | None) -> dict[str, Any]:
    left, right = _index_at(conn, code, start), _index_at(conn, code, end)
    return {
        "start": left["value"] if left else None,
        "end": right["value"] if right else None,
        "start_date": left["date"] if left else None,
        "end_date": right["date"] if right else None,
        "return": (
            right["value"] / left["value"] - 1
            if left and right and left["value"]
            else None
        ),
    }


def _top_codes_at(conn: sqlite3.Connection, signal: str, n: int = TOP_BENCH_N) -> list[str]:
    return [
        row["code"]
        for row in conn.execute(
            "SELECT code FROM fitted_core_pick WHERE signal_date=? AND core_rank<=? ORDER BY core_rank",
            (signal, n),
        )
    ]


def _next_rank_context(
    conn: sqlite3.Connection,
    signal: str,
) -> tuple[str | None, dict[str, dict[str, Any]], set[str]]:
    """下一节点排名 + 防御排除集; 用于展示这一段结束后的名次变化。"""
    next_signal = _next_node_signal(conn, signal)
    if not next_signal:
        return None, {}, set()
    ranks = {
        row["code"]: {
            # pre_rank 是剔除防御池后的同口径排名; core_rank 在卖出补行里是全池排名，不可直接比较。
            "rank": row["pre_rank"],
            "action": row["action"],
            "excluded": bool(row["excluded"]),
        }
        for row in conn.execute(
            "SELECT code, pre_rank, action, excluded FROM fitted_core_pick WHERE signal_date=?",
            (next_signal,),
        )
    }
    summary = conn.execute(
        "SELECT excluded_json FROM fitted_core_summary WHERE signal_date=?",
        (next_signal,),
    ).fetchone()
    excluded = {
        str(code) for code in (json.loads(summary["excluded_json"] or "[]") if summary else [])
    }
    return next_signal, ranks, excluded


def list_nodes(
    conn: sqlite3.Connection,
    start: str | None = None,
    end: str | None = None,
) -> list[dict[str, Any]]:
    """节点列表: 持仓、买卖动作计数、节点区间收益, 以及前 10 名/沪深300 对照。"""
    nodes = core_store.list_nodes(conn, start, end)
    if not nodes:
        return []
    holdings = core_store.holdings_by_node(conn, start, end)
    counts = core_store.action_counts(conn, start, end)
    bench = _top_codes(conn, start, end)
    held_codes = {p["code"] for items in holdings.values() for p in items}
    bench_codes = {c for items in bench.values() for c in items}
    codes = sorted(held_codes | bench_codes)
    data_end = max((n["next_rebalance"] or n["signal_date"]) for n in nodes)
    prices = load_price_range(conn, codes, nodes[0]["signal_date"], data_end)
    index = _index_closes(conn, attribution.HS300_CODE, nodes[0]["signal_date"], data_end)

    out: list[dict[str, Any]] = []
    for node in nodes:
        signal, settle = node["signal_date"], node["next_rebalance"]
        items = holdings.get(signal, [])
        action = counts.get(signal, {})
        index0, index1 = index.get(signal), index.get(settle) if settle else None
        out.append(
            {
                "signal_date": signal,
                "next_rebalance": settle,
                "generated_at": node["generated_at"],
                "rule_version": display_rule_version(node["rule_version"]),
                "scored": node["scored"],
                "holdings": [{"code": p["code"], "name": p.get("name"), "core_rank": p["core_rank"]} for p in items],
                "counts": {
                    "hold": action.get("hold", 0),
                    "buy": action.get("buy", 0),
                    "sell": action.get("sell", 0),
                },
                "return": _equal_weight(prices, [p["code"] for p in items], signal, settle),
                "top10_return": _equal_weight(prices, bench.get(signal, []), signal, settle),
                "hs300_return": (index1 / index0 - 1) if index0 and index1 else None,
            }
        )
    return out


def detail(conn: sqlite3.Connection, signal: str) -> dict[str, Any]:
    """单个节点: 持仓/卖出的决策日收盘价、持有区间收益, 以及评分前 20。

    额外给出这一段开始/结束时的策略净值，以及评分前 20 在下一节点的排名，
    方便直接对照“这一周名次怎么变、净值从哪走到哪”。
    """
    node = core_store.get_node(conn, signal)
    override = False
    if node is None:
        # 周中防御触发日没有 5 日节点，但有 core 强换决策；同样允许展开明细。
        node = core_store.get_override(conn, signal)
        if node is None:
            raise ValueError(f"{signal} 不是换仓节点")
        override = True
        node = {**node, "scored": None, "min_aum_yi": None}
    as_of = conn.execute("SELECT MAX(date) FROM etf_daily").fetchone()[0]
    next_signal, next_ranks, next_excluded = _next_rank_context(conn, signal)
    ongoing = next_signal is None
    mark = as_of if ongoing else next_signal
    picks = node["holdings"] + node["sells"] + node["ranked"]
    top_codes = _top_codes_at(conn, signal)
    if not top_codes:
        # 周中强换只有 override_pick，没有常规节点榜；用当日强换榜的前 10 做对照。
        top_codes = [p["code"] for p in node.get("ranked", []) if (p.get("core_rank") or 999) <= TOP_BENCH_N]
    codes = sorted({p["code"] for p in picks} | set(top_codes))
    load_end = max(d for d in (signal, mark) if d)
    prices = load_price_range(conn, codes, signal, load_end)

    def enrich(pick: dict[str, Any]) -> dict[str, Any]:
        row = dict(pick)
        code = pick["code"]
        sell_at = "close" if pick.get("action") == "sell" else None
        entry = price_at(prices, code, signal)
        period_exit = price_at(prices, code, mark) if mark else None
        entry_date = exit_date = None
        exit_ = None
        ret = None
        period_ret = None
        if pick.get("held"):
            entry_date = signal
            exit_date = None if ongoing else next_signal
            exit_ = period_exit
            ret = exit_ / entry - 1 if entry and exit_ else None
            period_ret = ret
        elif sell_at:
            entry_date = signal
            exit_date = signal
            ret = 0.0  # 决策日收盘已退出, 不再承担后续涨跌
            period_ret = 0.0
        elif entry and period_exit:
            # 只上榜、未持仓的标的: 区间收益仍按同一收盘窗口计算, 供轮动分析。
            period_ret = period_exit / entry - 1
        info = next_ranks.get(code)
        rank_end = info["rank"] if info and pick.get("action") != "sell" else None
        if pick.get("action") == "sell":
            rank_status = "sold"
        elif ongoing:
            rank_status = "ongoing"
        elif rank_end is not None:
            rank_status = "in"
        elif code in next_excluded:
            rank_status = "excluded"
        else:
            rank_status = "out"
        rank_start = (
            pick.get("pre_rank")
            if pick.get("action") == "sell"
            else pick["core_rank"]
        )
        row["theme"] = themes.theme_of(pick.get("name"))
        row["sell_at"] = sell_at
        row["price"] = entry
        row["entry_price"] = entry if pick.get("held") else None
        row["next_price"] = exit_ if pick.get("held") and not ongoing else None
        row["end_price"] = entry if sell_at else period_exit
        row["end_date"] = signal if sell_at else mark
        row["entry_date"] = entry_date
        row["exit_date"] = exit_date
        row["return"] = ret
        row["period_return"] = period_ret
        row["rank_start"] = rank_start
        row["rank_end"] = rank_end
        row["rank_delta"] = (
            rank_start - rank_end
            if rank_start is not None and rank_end is not None
            else None
        )
        row["rank_status"] = rank_status
        row["mark_price"] = exit_ if pick.get("held") and ongoing else None
        row["mark_date"] = mark if pick.get("held") and ongoing else None
        return row

    data = dict(node)
    data["holdings"] = [enrich(p) for p in node["holdings"]]
    data["sells"] = [enrich(p) for p in node["sells"]]
    data["ranked"] = [enrich(p) for p in node["ranked"]]
    data["override"] = override
    data["reason"] = node.get("reason")
    data["return"] = _equal_weight(prices, [p["code"] for p in node["holdings"]], signal, mark)
    data["top10_return"] = _equal_weight(prices, top_codes, signal, mark)
    data["hs300"] = _index_pair(conn, attribution.HS300_CODE, signal, mark)
    data["nav"] = {
        "start_date": signal,
        "end_date": mark,
        "core": _nav_pair(conn, "core", signal, mark),
        "gated": _nav_pair(conn, "gated", signal, mark),
        "defense": _nav_pair(conn, "defense", signal, mark),
        "hs300": data["hs300"],
        "top10_return": data["top10_return"],
    }
    data["rank_end_date"] = next_signal
    data["as_of"] = mark
    data["ongoing"] = ongoing
    return data


def timeline(
    conn: sqlite3.Connection,
    start: str | None = None,
    end: str | None = None,
) -> list[dict[str, Any]]:
    """持仓区间: 连续持有的节点合并成一段, 卖出节点即区间终点。"""
    nodes = core_store.list_nodes(conn, start, end)
    if not nodes:
        return []
    dates = [n["signal_date"] for n in nodes]
    holdings = core_store.holdings_by_node(conn, start, end)
    codes = sorted({p["code"] for items in holdings.values() for p in items})
    data_end = max((n["next_rebalance"] or n["signal_date"]) for n in nodes)
    prices = load_price_range(conn, codes, dates[0], data_end)

    spells: list[dict[str, Any]] = []
    live: dict[str, dict[str, Any]] = {}
    for date in dates:
        current = {p["code"]: p for p in holdings.get(date, [])}
        for code in [c for c in live if c not in current]:
            spell = live.pop(code)
            spell["exit"] = date
            spells.append(spell)
        for code, pick in current.items():
            opened = live.get(code)
            if opened is None:
                live[code] = {
                    "code": code,
                    "name": pick.get("name"),
                    "theme": themes.theme_of(pick.get("name")),
                    "entry": date,
                    "exit": None,
                    "nodes": 1,
                    "entry_rank": pick["core_rank"],
                    "last_rank": pick["core_rank"],
                }
            else:
                opened["nodes"] += 1
                opened["last_rank"] = pick["core_rank"]
    spells.extend(live.values())

    for spell in spells:
        entry, exit_ = spell["entry"], spell["exit"]
        spell["entry_price"] = price_at(prices, spell["code"], entry)
        spell["exit_price"] = price_at(prices, spell["code"], exit_) if exit_ else None
        p0, p1 = spell["entry_price"], spell["exit_price"]
        spell["holding"] = exit_ is None
        spell["return"] = p1 / p0 - 1 if p0 and p1 else None
    spells.sort(key=lambda s: (s["entry"], s["code"]))
    return spells
