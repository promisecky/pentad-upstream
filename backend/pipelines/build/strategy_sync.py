"""把最新 legacy 节点/归因同步到 L3 strategy_* 表。

策略页只读 L3；本模块负责让 L3 与 legacy 引擎保持同口径：
- core：5 日节点持仓、交易、状态；节点收盘同时完成卖出和买入；
- gated：core + MA250 门控，现金节点也落库（不能因为没有持仓就消失）；
- defense：由 `defense_live.rebuild` 按 fact_macro_daily.risk_condition 日度生成，
  周中触发锁到下一节点；防御篮子按 ≤ 决策日的数据计算（含 MA60 水下过滤）。
- nav：三策略统一用日度账本的持仓复利（`strategy_ledger.rebuild` 写），
  不再从 attribution 或迁移曲线取。成交明细是决策日收盘口径。所有日期统一为 YYYY-MM-DD。

这样 `fitted_core_*` 是原始事实源，`strategy_*` 是读模型；两者由同一节点链生成，
不会出现今日页 5 只、交易记录页 3 只的情况。
"""

from __future__ import annotations

import sqlite3
from typing import Any

from domains.facts import store as analytics_repo
from domains.scoring.core import decisions as core_decisions
from domains.scoring.core import store as core_store
from domains.shared.db import get_conn
from domains.strategy import store as strategy_store
from legacy.daily_review import attribution
from legacy.migration import strategy_backfill
from pipelines.build import defense_live
from pipelines.build import ledger as strategy_ledger
from pipelines.build import macro_facts as analytics_backfill


def _price(conn: sqlite3.Connection, code: str, day: str | None, field: str = "close") -> float | None:
    if not day or field not in ("open", "close"):
        return None
    row = conn.execute(f"SELECT {field} FROM etf_daily WHERE code=? AND date=?", (code, day)).fetchone()
    value = row[0] if row else None
    return float(value) if value is not None else None


def _gate_above(
    conn: sqlite3.Connection,
    day: str,
    fallback_gate: str | None,
) -> bool:
    """节点日是否在 MA250 上方；宏观缺失时退回 attribution 的 gate。"""
    macro = analytics_repo.get_macro(conn, day)
    if macro and macro.get("hs300_ma250") is not None:
        return float(macro["hs300_close"]) > float(macro["hs300_ma250"])
    return fallback_gate == "above"


def _entry_date(
    action: str,
    code: str,
    node_day: str,
    previous: dict[str, str],
) -> str:
    """决策日收盘再平衡；继续持有沿用首次买入日。"""
    if action == "buy" or code not in previous:
        return node_day
    return previous[code]


def _sync_core_gated(conn: sqlite3.Connection, attr: dict[str, Any]) -> dict[str, int]:
    strategy_store.delete_strategy_nodes(conn, "core")
    strategy_store.delete_strategy_nodes(conn, "gated")

    attr_by_day = {str(p["signal_date"])[:10]: p for p in attr.get("cumulative") or []}

    state_rows: dict[str, list[dict[str, Any]]] = {"core": [], "gated": []}
    holding_rows: dict[str, dict[str, list[dict[str, Any]]]] = {"core": {}, "gated": {}}
    trade_rows: dict[str, dict[str, list[dict[str, Any]]]] = {"core": {}, "gated": {}}
    core_events: list[dict[str, Any]] = []
    gate_events: list[dict[str, Any]] = []

    core_entry: dict[str, str] = {}
    gated_entry: dict[str, str] = {}
    previous_gated: list[str] = []
    previous_gate: bool | None = None
    counts = {"core_holdings": 0, "gated_holdings": 0, "trades": 0, "events": 0}

    for decision in core_decisions.decisions(conn):
        day = decision["date"]
        is_node = decision["kind"] == "node"
        node_day = decision.get("node_date") or day
        picks = decision["picks"]
        held = [p for p in picks if p.get("held")]
        weight = round(1 / len(held), 6) if held else 0.0

        core_rows: list[dict[str, Any]] = []
        for pick in held:
            code = pick["code"]
            entry = _entry_date(pick["action"], code, day, core_entry)
            core_entry[code] = entry
            core_rows.append({"effective_date": day, "code": code, "weight": weight, "entry_date": entry})
        current_core = {p["code"] for p in held}
        core_entry = {c: d for c, d in core_entry.items() if c in current_core}
        holding_rows["core"][day] = core_rows
        state_rows["core"].append(
            {
                "strategy_id": "core",
                "date": day,
                "state": "normal",
                "reason": decision.get("reason") or ("5日节点" if is_node else "defense_exclusion"),
                "node_date": node_day,
                "decision_kind": decision["kind"],
            }
        )
        counts["core_holdings"] += len(core_rows)
        if not is_node:
            core_events.append(
                {
                    "event_date": day,
                    "event_type": "core_defense_exclusion",
                    "from_state": "normal",
                    "to_state": "normal",
                    "node_date": node_day,
                    "reason": decision.get("reason"),
                }
            )

        core_trades: list[dict[str, Any]] = []
        for pick in picks:
            action = pick["action"]
            if action not in ("buy", "sell", "hold"):
                continue
            code = pick["code"]
            # 当前执行口径：决策日收盘同时完成卖出和买入，避免开盘买/收盘卖的日内往返。
            core_trades.append(
                {
                    "trade_date": day,
                    "code": code,
                    "action": action,
                    "weight": weight if action in ("buy", "hold") else None,
                    "price": _price(conn, code, day, "close"),
                    "reason": "节点调仓" if is_node else decision.get("reason") or "防御联动换出",
                }
            )
        trade_rows["core"][day] = core_trades
        counts["trades"] += len(core_trades)

        if is_node:
            gate_above = _gate_above(conn, day, (attr_by_day.get(day) or {}).get("gate"))
        else:
            # 年线状态只在 core 节点切换；强换日沿用上一节点。
            gate_above = bool(previous_gate)
        gated_reason = (
            ("ma250_above" if gate_above else "ma250_below_cash")
            if is_node
            else (decision.get("reason") or "defense_exclusion")
            if gate_above
            else "ma250_below_cash"
        )
        state_rows["gated"].append(
            {
                "strategy_id": "gated",
                "date": day,
                "state": "normal" if gate_above else "cash",
                "reason": gated_reason,
                "node_date": node_day,
                "decision_kind": decision["kind"],
            }
        )

        gated_rows: list[dict[str, Any]] = []
        gated_trades: list[dict[str, Any]] = []
        if gate_above:
            for pick in held:
                code = pick["code"]
                if previous_gate is not True or code not in gated_entry:
                    gated_entry[code] = day
                gated_rows.append(
                    {
                        "effective_date": day,
                        "code": code,
                        "weight": weight,
                        "entry_date": gated_entry[code],
                    }
                )
            if previous_gate is not True:
                # 从空仓恢复：决策日收盘买入目标。
                for pick in held:
                    gated_trades.append(
                        {
                            "trade_date": day,
                            "code": pick["code"],
                            "action": "buy",
                            "weight": weight,
                            "price": _price(conn, pick["code"], day, "close"),
                            "reason": "年线恢复开仓",
                        }
                    )
            else:
                reason = "年线上方沿用原始" if is_node else (decision.get("reason") or "防御联动换出")
                gated_trades = [{**trade, "reason": reason} for trade in core_trades]
            current_gated = {p["code"] for p in held}
            gated_entry = {c: d for c, d in gated_entry.items() if c in current_gated}
        else:
            if previous_gate is True:
                # 年线下方：节点收盘把上一段持仓全部卖出。
                for code in previous_gated:
                    gated_trades.append(
                        {
                            "trade_date": day,
                            "code": code,
                            "action": "sell",
                            "weight": None,
                            "price": _price(conn, code, day, "close"),
                            "reason": "年线下方空仓",
                        }
                    )
            gated_entry = {}
        holding_rows["gated"][day] = gated_rows
        trade_rows["gated"][day] = gated_trades
        counts["gated_holdings"] += len(gated_rows)
        counts["trades"] += len(gated_trades)

        if is_node:
            if previous_gate is True and not gate_above:
                gate_events.append(
                    {
                        "event_date": day,
                        "event_type": "gate_cash",
                        "from_state": "normal",
                        "to_state": "cash",
                        "node_date": day,
                        "reason": "ma250_below",
                    }
                )
            elif previous_gate is False and gate_above:
                gate_events.append(
                    {
                        "event_date": day,
                        "event_type": "gate_reopen",
                        "from_state": "cash",
                        "to_state": "normal",
                        "node_date": day,
                        "reason": "ma250_above",
                    }
                )
        previous_gate = gate_above
        previous_gated = [p["code"] for p in held] if gate_above else []

    strategy_store.replace_state(conn, state_rows["core"] + state_rows["gated"])
    for strategy in ("core", "gated"):
        for day, rows in holding_rows[strategy].items():
            strategy_store.replace_holdings(conn, strategy, day, rows)
        for day, rows in trade_rows[strategy].items():
            strategy_store.replace_trades(conn, strategy, day, rows)
    strategy_store.replace_events(conn, "core", core_events)
    strategy_store.replace_events(conn, "gated", gate_events)
    counts["events"] = len(core_events) + len(gate_events)
    return counts


def _sync_defense_normal(conn: sqlite3.Connection) -> int:
    """防御 normal 段按定义沿用进攻策略：用 core 的持仓/交易覆盖 live normal 节点。

    这样交易记录对照表里“进攻”和“防御策略（正常）”不会出现同一天同持仓却不同收益；
    防御 active 节点保留 defense_live 计算的点时篮子/指标。
    """
    dates = [
        str(row["date"])[:10]
        for row in conn.execute(
            "SELECT date FROM strategy_state WHERE strategy_id='defense' AND state='normal' ORDER BY date"
        )
    ]
    synced = 0
    for day in dates:
        holdings = strategy_store.holdings(conn, "core", day)
        if not holdings:
            continue
        strategy_store.replace_holdings(
            conn,
            "defense",
            day,
            [
                {
                    "effective_date": holding.get("effective_date") or day,
                    "code": holding["code"],
                    "weight": holding["weight"],
                    "entry_date": holding.get("entry_date"),
                }
                for holding in holdings
            ],
        )
        trades = [
            {**dict(row), "reason": "沿用原始"}
            for row in conn.execute(
                "SELECT signal_date, trade_date, code, action, weight, price, reason "
                "FROM strategy_trade WHERE strategy_id='core' AND signal_date=?",
                (day,),
            )
        ]
        strategy_store.replace_trades(conn, "defense", day, trades)
        synced += 1
    return synced


def sync_all(
    conn: sqlite3.Connection | None = None,
    macro: dict[str, Any] | None = None,
    basket_fn: Any = None,
    since: str | None = None,
) -> dict[str, Any]:
    """重建 L3：core/gated 共用合并决策，defense 可按 since 增量，nav 由日度账本统一写。"""
    conn = conn or get_conn()
    for ensure in (core_store.ensure_schema, analytics_repo.ensure_schema, strategy_store.ensure_schema):
        ensure(conn)

    # gated 的节点状态依赖 MA250/breadth60；调用方已重建 macro 时直接复用。
    macro = macro or analytics_backfill.rebuild_macro(conn, start=since or "2015-01-01")

    attr = attribution.build(conn)

    counts = _sync_core_gated(conn, attr)
    # core/gated 排名来自 fitted 数据；防御排名/持仓/事件由 live defense 按 since 增量写。
    strategy_backfill.backfill_rankings(conn)
    live = defense_live.rebuild(conn, basket_fn=basket_fn, since=since)
    # defense normal 节点按定义沿用 core 的持仓/交易；defense active 节点保留 live 篮子。
    counts["defense_normal_nodes"] = _sync_defense_normal(conn)
    # 日度账本最后重建：三策略的 nav/state_daily/positions/trades 同一口径。
    counts["ledger"] = strategy_ledger.rebuild(conn)
    counts.update(
        {
            "macro_rows": int(macro.get("rows") or 0),
            "core_nav": len(strategy_store.nav(conn, "core")),
            "gated_nav": len(strategy_store.nav(conn, "gated")),
            "defense_nav": len(strategy_store.nav(conn, "defense")),
            "defense_live": live,
        }
    )
    return counts
