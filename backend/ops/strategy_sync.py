"""把最新 legacy 节点/归因同步到 L3 strategy_* 表。

策略页只读 L3；本模块负责让 L3 与 legacy 引擎保持同口径：
- core：5 日节点持仓、交易、状态；节点收盘同时完成卖出和买入；
- gated：core + MA250 门控，现金节点也落库（不能因为没有持仓就消失）；
- defense：历史节点来自迁移快照，最新防御篮子由防御预览单独展示，不混入持仓；
- nav：core/gated 用 attribution 的日收益按“先记净值、再应用次日收益”复利；
  defense 用迁移曲线并归一到 1.0。nav 仍是历史回测口径，成交明细是决策日收盘口径。所有日期统一为 YYYY-MM-DD。

这样 `fitted_core_*` 是原始事实源，`strategy_*` 是读模型；两者由同一节点链生成，
不会出现今日页 5 只、交易记录页 3 只的情况。
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from data.store import analytics_repo
from data.store.database import get_conn
from ops import analytics_backfill, strategy_backfill, strategy_ledger
from pages.daily.review import attribution
from services import strategy_store
from services.scoring.core import store as core_store

SEED = Path(__file__).resolve().parents[1] / "seed"
DEFENSE_CURVE_PATH = SEED / "legacy_defense_curve.json"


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


def _with_metrics(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """补 daily_return/drawdown；nav 起点必须是 1.0。"""
    out: list[dict[str, Any]] = []
    peak = 1.0
    prev: float | None = None
    for point in points:
        nav = float(point["nav"])
        peak = max(peak, nav)
        out.append(
            {
                "date": str(point["date"])[:10],
                "nav": round(nav, 8),
                "daily_return": None if prev is None else round(nav / prev - 1, 8),
                "drawdown": round(nav / peak - 1, 8),
            }
        )
        prev = nav
    return out


def _nav_from_attribution(attr: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """core/gated 日净值：信号日先记当前 nav，再把 signal_date→next_signal 的“日收益”应用到下一天。

    attribution 的 cumulative.core 是累计值，不能再次复利；逐日收益在 days[].core_mean。
    """
    core: list[dict[str, Any]] = []
    gated: list[dict[str, Any]] = []
    nav_core = 1.0
    nav_gated = 1.0
    days = attr.get("days") or []
    points = attr.get("cumulative") or []
    for index, point in enumerate(points):
        day = str(point["signal_date"])[:10]
        core.append({"date": day, "nav": nav_core})
        gated.append({"date": day, "nav": nav_gated})
        daily = days[index].get("core_mean") if index < len(days) else None
        if daily is not None:
            nav_core *= 1 + float(daily)
            if point.get("gate") == "above":
                nav_gated *= 1 + float(daily)
    return _with_metrics(core), _with_metrics(gated)


def _nav_from_defense_curve() -> list[dict[str, Any]]:
    if not DEFENSE_CURVE_PATH.is_file():
        return []
    points = json.loads(DEFENSE_CURVE_PATH.read_text(encoding="utf-8"))
    if not points:
        return []
    base = float(points[0]["nav"])
    return _with_metrics([{"date": p["date"], "nav": float(p["nav"]) / base} for p in points])


def _picks_by_day(conn: sqlite3.Connection) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for row in conn.execute(
        "SELECT signal_date, code, name, core_rank, core_score, held, action, pre_rank "
        "FROM fitted_core_pick ORDER BY signal_date, core_rank"
    ):
        out.setdefault(row["signal_date"], []).append(dict(row))
    return out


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
    strategy_store.delete_strategy(conn, "core")
    strategy_store.delete_strategy(conn, "gated")

    nodes = core_store.list_nodes(conn)
    picks_by_day = _picks_by_day(conn)
    attr_by_day = {str(p["signal_date"])[:10]: p for p in attr.get("cumulative") or []}

    state_rows: dict[str, list[dict[str, Any]]] = {"core": [], "gated": []}
    holding_rows: dict[str, dict[str, list[dict[str, Any]]]] = {"core": {}, "gated": {}}
    trade_rows: dict[str, dict[str, list[dict[str, Any]]]] = {"core": {}, "gated": {}}
    event_rows: list[dict[str, Any]] = []

    core_entry: dict[str, str] = {}
    gated_entry: dict[str, str] = {}
    previous_gated: list[str] = []
    previous_gate: bool | None = None
    counts = {"core_holdings": 0, "gated_holdings": 0, "trades": 0, "events": 0}

    for node in nodes:
        day = str(node["signal_date"])[:10]
        picks = picks_by_day.get(day, [])
        held = [p for p in picks if p["held"]]
        weight = round(1 / len(held), 6) if held else 0.0

        core_rows: list[dict[str, Any]] = []
        for pick in held:
            code = pick["code"]
            entry = _entry_date(pick["action"], code, day, core_entry)
            core_entry[code] = entry
            core_rows.append({"effective_date": day, "code": code, "weight": weight, "entry_date": entry})
        # 卖出/掉出名单的名字从 entry 里移除；之后再买回会重新记日期。
        current_core = {p["code"] for p in held}
        core_entry = {c: d for c, d in core_entry.items() if c in current_core}
        holding_rows["core"][day] = core_rows
        state_rows["core"].append(
            {
                "strategy_id": "core",
                "date": day,
                "state": "normal",
                "reason": "5日节点",
                "node_date": day,
            }
        )
        counts["core_holdings"] += len(core_rows)

        core_trades: list[dict[str, Any]] = []
        for pick in picks:
            action = pick["action"]
            if action not in ("buy", "sell", "hold"):
                continue
            code = pick["code"]
            # 当前执行口径：决策日收盘同时完成卖出和买入，避免开盘买/收盘卖的日内往返。
            trade_date = day
            price = _price(conn, code, trade_date, "close")
            core_trades.append(
                {
                    "trade_date": trade_date,
                    "code": code,
                    "action": action,
                    "weight": weight if action in ("buy", "hold") else None,
                    "price": price,
                    "reason": "节点调仓",
                }
            )
        trade_rows["core"][day] = core_trades
        counts["trades"] += len(core_trades)

        attr_point = attr_by_day.get(day) or {}
        gate_above = _gate_above(conn, day, attr_point.get("gate"))
        gated_state = "normal" if gate_above else "cash"
        state_rows["gated"].append(
            {
                "strategy_id": "gated",
                "date": day,
                "state": gated_state,
                "reason": "ma250_above" if gate_above else "ma250_below_cash",
                "node_date": day,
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
                    code = pick["code"]
                    gated_trades.append(
                        {
                            "trade_date": day,
                            "code": code,
                            "action": "buy",
                            "weight": weight,
                            "price": _price(conn, code, day, "close"),
                            "reason": "年线恢复开仓",
                        }
                    )
            else:
                gated_trades = [{**trade, "reason": "年线上方沿用原始"} for trade in core_trades]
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

        if previous_gate is True and not gate_above:
            event_rows.append(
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
            event_rows.append(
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
    strategy_store.replace_events(conn, "gated", event_rows)
    counts["events"] = len(event_rows)
    return counts


def _sync_defense_normal(conn: sqlite3.Connection) -> int:
    """防御 normal 段按定义沿用原始：用 core 的持仓/交易覆盖迁移种子。

    这样交易记录对照表里“原始”和“策略+防御（正常）”不会出现同一天同持仓却不同收益；
    防御 active 节点仍保留迁移快照的防御篮子/指标。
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


def sync_all(conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """全量重建 L3。先跑迁移（defense），再用 legacy 节点覆盖 core/gated。"""
    conn = conn or get_conn()
    for ensure in (core_store.ensure_schema, analytics_repo.ensure_schema, strategy_store.ensure_schema):
        ensure(conn)

    # gated 的节点状态依赖 MA250/breadth60；先刷新 L2 宏观，保证独立调用 sync_all 也正确。
    macro = analytics_backfill.rebuild_macro(conn)
    strategy_backfill.backfill_nodes(conn)
    strategy_backfill.backfill_defense_factors(conn)
    strategy_backfill.backfill_events(conn)

    attr = attribution.build(conn)
    core_nav, gated_nav = _nav_from_attribution(attr)
    defense_nav = _nav_from_defense_curve()

    counts = _sync_core_gated(conn, attr)
    counts["defense_normal_nodes"] = _sync_defense_normal(conn)
    # delete_strategy 会连同 nav/ranking 一起清掉；必须在它之后写净值，再重建排名。
    strategy_store.replace_nav(conn, "core", core_nav)
    strategy_store.replace_nav(conn, "gated", gated_nav)
    strategy_store.replace_nav(conn, "defense", defense_nav)
    strategy_backfill.backfill_rankings(conn)
    # 日度账本最后重建：它读的是已落库的节点状态/持仓/交易/净值。
    counts["ledger"] = strategy_ledger.rebuild(conn)
    counts.update(
        {
            "macro_rows": int(macro.get("rows") or 0),
            "core_nav": len(core_nav),
            "gated_nav": len(gated_nav),
            "defense_nav": len(defense_nav),
        }
    )
    return counts
