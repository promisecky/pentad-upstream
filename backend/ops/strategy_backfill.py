"""Phase 2/3 迁移：把 legacy 数据导入 L3 策略实体。

历史阶段先以“迁移适配器”方式写入新表，验证读路径后再重写计算引擎。
来源：
- 日/周 core 排名：fitted_daily_pick / fitted_core_pick
- 三策略节点持仓：seed/legacy_strategy_holdings.json（由旧事件回测导出）
- 三策略净值：attribution 日度曲线 + seed/legacy_defense_curve.json
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from data.store import analytics_repo
from data.store.database import get_conn
from domain.entities import StrategyId
from pages.daily.review import attribution
from services import strategy_store

SEED = Path(__file__).resolve().parents[1] / "seed"
HOLDINGS_PATH = SEED / "legacy_strategy_holdings.json"
DEFENSE_CURVE_PATH = SEED / "legacy_defense_curve.json"


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _node_rows() -> list[dict[str, Any]]:
    return _load(HOLDINGS_PATH)["nodes"]


def backfill_rankings(conn: sqlite3.Connection) -> dict[str, int]:
    """core/gated 周排名来自节点；defense 周排名来自迁移快照。"""
    strategy_store.ensure_schema(conn)
    n = 0
    for day, rows in _group(
        conn.execute(
            "SELECT signal_date, code, core_rank, core_score FROM fitted_core_pick ORDER BY signal_date, core_rank"
        )
    ).items():
        for strategy in (StrategyId.CORE, StrategyId.GATED):
            n += strategy_store.replace_ranking(
                conn, strategy.value, day, "weekly",
                [{"rank": r[1], "code": r[0], "score": r[2], "source": "legacy"} for r in rows],
            )
    daily = _group(
        conn.execute(
            "SELECT signal_date, code, pick_rank, baseline_score FROM fitted_daily_pick "
            "WHERE bucket='core' ORDER BY signal_date, pick_rank"
        )
    )
    for day, rows in daily.items():
        n += strategy_store.replace_ranking(
            conn, StrategyId.CORE.value, day, "daily",
            [{"rank": r[1], "code": r[0], "score": r[2], "source": "legacy"} for r in rows],
        )
    for node in _node_rows():
        if node.get("defense_active"):
            ranking = [
                {
                    "rank": i + 1,
                    "code": h["code"],
                    "score": h.get("score"),
                    "source": "migration",
                }
                for i, h in enumerate(sorted(node["defense"], key=lambda x: -(x.get("score") or -1)))
                if h["code"] != "511010"
            ]
            n += strategy_store.replace_ranking(conn, StrategyId.DEFENSE.value, node["date"], "weekly", ranking)
    return {"ranking_rows": n}


def _group(cursor: Any) -> dict[str, list[tuple]]:
    out: dict[str, list[tuple]] = {}
    for row in cursor:
        out.setdefault(str(row[0]), []).append(tuple(row[1:]))
    return out


def _close(conn: sqlite3.Connection, code: str, date: str) -> float | None:
    row = conn.execute("SELECT close FROM etf_daily WHERE code=? AND date=?", (code, date)).fetchone()
    return float(row["close"]) if row and row["close"] is not None else None


def backfill_nodes(conn: sqlite3.Connection) -> dict[str, int]:
    strategy_store.ensure_schema(conn)
    nodes = _node_rows()
    holdings_n = trades_n = state_n = 0
    prev: dict[str, dict[str, float]] = {"core": {}, "gated": {}, "defense": {}}
    for node in nodes:
        day = node["date"]
        states = {
            StrategyId.CORE: ("normal", "5日节点"),
            StrategyId.GATED: (
                "normal" if node["gate"] else "cash",
                "ma250_above" if node["gate"] else "ma250_below_cash",
            ),
            StrategyId.DEFENSE: (
                "defense" if node.get("defense_active") else "normal",
                f"defense_trigger={node.get('trigger')}" if node.get("defense_active") else "normal",
            ),
        }
        for strategy, (state, reason) in states.items():
            strategy_store.replace_state(
                conn,
                [{"strategy_id": strategy.value, "date": day, "state": state, "reason": reason, "node_date": day}],
            )
            state_n += 1
        targets = {
            StrategyId.CORE: node.get("core", []),
            StrategyId.GATED: node.get("gated", []),
            StrategyId.DEFENSE: node.get("defense", []) if node.get("defense_active") else node.get("core", []),
        }
        for strategy, items in targets.items():
            rows = []
            for h in items:
                weight = float(h.get("weight") or 0)
                rows.append(
                    {
                        "effective_date": day,
                        "code": h["code"],
                        "weight": weight,
                        "entry_date": h.get("entry_date"),
                    }
                )
            holdings_n += strategy_store.replace_holdings(conn, strategy.value, day, rows)
            current = {h["code"]: float(h.get("weight") or 0) for h in items}
            trades = []
            for code in sorted(set(prev[strategy.value]) | set(current)):
                before, after = prev[strategy.value].get(code, 0.0), current.get(code, 0.0)
                if before == 0 and after > 0:
                    action = "buy"
                elif before > 0 and after == 0:
                    action = "sell"
                elif before > 0 and after > 0:
                    action = "hold"
                else:
                    continue
                reason = states[strategy][1]
                if (
                    strategy == StrategyId.DEFENSE
                    and node.get("defense_active")
                    and node.get("trigger") != day
                ):
                    # 触发日之后的节点再平衡不是新触发，避免所有防御调仓都写成 defense_trigger。
                    reason = "防御锁定 · 节点调仓"
                trades.append(
                    {
                        "trade_date": day,
                        "code": code,
                        "action": action,
                        "weight": after or None,
                        "price": _close(conn, code, day),
                        # 用该策略自己的 reason; 不能复用 states 循环残留的最后一个 state。
                        "reason": reason,
                    }
                )
            trades_n += strategy_store.replace_trades(conn, strategy.value, day, trades)
            prev[strategy.value] = current
    return {"state_rows": state_n, "holding_rows": holdings_n, "trade_rows": trades_n}


def _nav_rows(points: list[dict[str, Any]], key: str | None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    peak = -1e18
    prev_nav = None
    for p in points:
        value = p.get(key) if key else p.get("nav")
        if value is None:
            continue
        nav = (1 + value) if key else value
        peak = max(peak, nav)
        rows.append(
            {
                "date": str(p["signal_date"] if "signal_date" in p else p["date"])[:10],
                "nav": round(nav, 8),
                "daily_return": None if prev_nav is None else round(nav / prev_nav - 1, 8),
                "drawdown": round(nav / peak - 1, 8),
            }
        )
        prev_nav = nav
    return rows


def backfill_events(conn: sqlite3.Connection) -> dict[str, int]:
    strategy_store.ensure_schema(conn)
    defense_events: list[dict[str, Any]] = []
    gate_events: list[dict[str, Any]] = []
    prev_defense = False
    prev_gate = True
    prev_core: list[dict[str, Any]] = []
    trigger_trades = 0
    for node in _node_rows():
        day = node["date"]
        is_defense = bool(node.get("defense_active"))
        if is_defense and not prev_defense:
            trigger = node.get("trigger") or day
            defense_events.append(
                {
                    "event_date": trigger,
                    "event_type": "defense_trigger",
                    "from_state": "normal",
                    "to_state": "defense",
                    "node_date": day,
                    "reason": trigger,
                }
            )
            # 触发日是周中，不属于换仓节点；为它单独落一条卖出原始/买入防御的交易记录。
            trades = [
                {
                    "trade_date": trigger,
                    "code": p["code"],
                    "action": "sell",
                    "weight": None,
                    "price": _close(conn, p["code"], trigger),
                    "reason": "defense_trigger",
                }
                for p in prev_core
            ] + [
                {
                    "trade_date": trigger,
                    "code": p["code"],
                    "action": "buy",
                    "weight": p.get("weight"),
                    "price": _close(conn, p["code"], trigger),
                    "reason": "defense_trigger",
                }
                for p in (node.get("defense") or [])
            ]
            trigger_trades += strategy_store.replace_trades(conn, StrategyId.DEFENSE.value, trigger, trades)
        elif prev_defense and not is_defense:
            defense_events.append(
                {
                    "event_date": day,
                    "event_type": "defense_recover",
                    "from_state": "defense",
                    "to_state": "normal",
                    "node_date": day,
                    "reason": "node_normal",
                }
            )
        prev_core = node.get("core") or prev_core
        prev_defense = is_defense
        if not node["gate"] and prev_gate:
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
        elif node["gate"] and not prev_gate:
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
        prev_gate = bool(node["gate"])
    return {
        "defense": strategy_store.replace_events(conn, StrategyId.DEFENSE.value, defense_events),
        "gated": strategy_store.replace_events(conn, StrategyId.GATED.value, gate_events),
        "trigger_trade_rows": trigger_trades,
    }


def backfill_nav(conn: sqlite3.Connection) -> dict[str, int]:
    strategy_store.ensure_schema(conn)
    attr = attribution.build(conn)
    core_nav = _nav_rows(attr["cumulative"], "core")
    gated_nav = _nav_rows(attr["cumulative"], "gated")
    defense_points = _load(DEFENSE_CURVE_PATH)
    defense_nav = _nav_rows(defense_points, None)
    return {
        "core": strategy_store.replace_nav(conn, StrategyId.CORE.value, core_nav),
        "gated": strategy_store.replace_nav(conn, StrategyId.GATED.value, gated_nav),
        "defense": strategy_store.replace_nav(conn, StrategyId.DEFENSE.value, defense_nav),
    }


def backfill_defense_factors(conn: sqlite3.Connection) -> dict[str, int]:
    analytics_repo.ensure_schema(conn)
    rows_n = days = 0
    for node in _node_rows():
        if not node.get("defense_active"):
            continue
        rows = []
        for h in node.get("defense", []):
            if h["code"] == "511010":
                continue
            rows.append(
                {
                    "code": h["code"],
                    "down_capture": h.get("down_capture"),
                    "down_excess": h.get("down_excess"),
                    "beta60": h.get("beta"),
                    "vol60": h.get("vol"),
                    "dd120": h.get("dd120"),
                    "amount_yi": h.get("amount_yi"),
                    "hard_floor_pass": True,
                    "defense_score": h.get("score"),
                    "corr_max": None,
                    "selected": True,
                    "selection_status": "入选",
                }
            )
        if rows:
            rows_n += analytics_repo.replace_defense(conn, node["date"], rows)
            days += 1
    return {"rows": rows_n, "days": days}


def backfill_all(conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    conn = conn or get_conn()
    result = {
        "rankings": backfill_rankings(conn),
        "nodes": backfill_nodes(conn),
        "defense_factors": backfill_defense_factors(conn),
        "events": backfill_events(conn),
        "nav": backfill_nav(conn),
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    return result


if __name__ == "__main__":
    from data.store.database import get_conn

    print(backfill_all(get_conn()))
