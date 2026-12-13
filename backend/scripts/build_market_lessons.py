#!/usr/bin/env python3
"""生成市场课三张静态教学图的数据。

数据全部来自当前库：
- allweather_state_daily：全天候净值、状态、宏观四象限输入
- allweather_position_daily / allweather_pnl_daily：逐日持仓、当日涨跌与贡献
- index_daily 000300：沪深300 日线
- 2026 纯进攻：从 2025-12-05 全天候进攻状态出发，强制保持进攻的反事实
- 2024 空仓转进攻：年线未转多时现金，年线转多且产品处于进攻后接回进攻

输出：frontend/src/features/docs/data/marketLessons.json
"""

from __future__ import annotations

import argparse
import json
import math
import sqlite3
import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

DEFAULT_DB = ROOT / "data" / "dailyscope.db"
DEFAULT_OUT = ROOT / "frontend" / "src" / "features" / "docs" / "data" / "marketLessons.json"

Window = dict[str, Any]


def _fmt_pct(value: float | None) -> str:
    if value is None or not math.isfinite(value):
        return "—"
    if abs(value) < 0.05:
        return "0.0%"
    return f"{value:+.1f}%" if value > 0 else f"{value:.1f}%"


def _normalise(values: Sequence[float | None]) -> list[float | None]:
    base = next((v for v in values if v is not None and v > 0), None)
    if base is None:
        return [None for _ in values]
    return [None if v is None else 100.0 * v / base for v in values]


def _max_drawdown(dates: Sequence[str], values: Sequence[float | None]) -> dict[str, Any]:
    peak: float | None = None
    peak_date: str | None = None
    worst = 0.0
    trough_date: str | None = None
    worst_peak_date: str | None = None
    for day, value in zip(dates, values):
        if value is None:
            continue
        if peak is None or value > peak:
            peak = value
            peak_date = day
        if peak:
            drawdown = value / peak - 1.0
            if drawdown < worst:
                worst = drawdown
                trough_date = day
                worst_peak_date = peak_date
    return {
        "value": round(worst * 100.0, 2),
        "peak": worst_peak_date,
        "trough": trough_date,
    }


def _return_from(dates: Sequence[str], values: Sequence[float | None], start: str) -> float | None:
    base: float | None = None
    last: float | None = None
    for day, value in zip(dates, values):
        if value is None:
            continue
        if day >= start and base is None:
            base = value
        last = value
    if base is None or last is None or base <= 0:
        return None
    return (last / base - 1.0) * 100.0


def _segment_return(
    dates: Sequence[str], values: Sequence[float | None], start: str, end: str
) -> float | None:
    first: float | None = None
    last: float | None = None
    for day, value in zip(dates, values):
        if value is None or day < start or day > end:
            continue
        if first is None:
            first = value
        last = value
    if first is None or last is None or first <= 0:
        return None
    return (last / first - 1.0) * 100.0


def _episodes(flags: Sequence[bool]) -> list[tuple[str, str, int]]:
    """连续 True 区间；第三个值是区间内的交易日数。"""
    out: list[tuple[str, str, int]] = []
    start: int | None = None
    for index, flag in enumerate(flags):
        if flag and start is None:
            start = index
        elif not flag and start is not None:
            out.append((str(start), str(index - 1), index - start))
            start = None
    if start is not None:
        out.append((str(start), str(len(flags) - 1), len(flags) - start))
    return out


def _load_index(conn: sqlite3.Connection, end: str) -> dict[str, tuple[dict[str, Any], float | None]]:
    rows = conn.execute(
        "SELECT date, open, close, low, high FROM index_daily "
        "WHERE code='000300' AND date <= ? ORDER BY date",
        (end,),
    ).fetchall()
    window: list[float] = []
    total = 0.0
    out: dict[str, tuple[dict[str, Any], float | None]] = {}
    for row in rows:
        close = float(row["close"]) if row["close"] is not None else None
        if close is not None:
            window.append(close)
            total += close
            if len(window) > 250:
                total -= window.pop(0)
        ma250 = total / 250.0 if close is not None and len(window) == 250 else None
        out[str(row["date"])[:10]] = (dict(row), ma250)
    return out


def _state_of(row: sqlite3.Row) -> str | None:
    below = row["hs300_below_ma250"]
    breadth = row["breadth60"]
    threshold = row["breadth_threshold"]
    if below is None or breadth is None or threshold is None:
        return None
    above = not bool(below)
    breadth_ok = float(breadth) >= float(threshold)
    if above:
        return "normal" if breadth_ok else "sentiment"
    return "recovery" if breadth_ok else "danger"


def _load_window(
    conn: sqlite3.Connection,
    index: dict[str, tuple[dict[str, Any], float | None]],
    start: str,
    end: str,
) -> list[dict[str, Any]]:
    from app.finance.allweather.reasons import reason_text

    rows = conn.execute(
        "SELECT date, nav, state, regime, breadth60, breadth_threshold, "
        "hs300_close, hs300_ma250, hs300_below_ma250, risk_condition, "
        "cash_weight, is_rebalance, reason "
        "FROM allweather_state_daily WHERE date BETWEEN ? AND ? ORDER BY date",
        (start, end),
    ).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        day = str(row["date"])[:10]
        item = index.get(day)
        if item is None:
            continue
        idx_row, ma250 = item
        if any(idx_row.get(key) is None for key in ("open", "close", "low", "high")):
            continue
        out.append(
            {
                "date": day,
                "nav": row["nav"],
                "state": row["state"],
                "regime": row["regime"],
                "breadth60": row["breadth60"],
                "threshold": row["breadth_threshold"],
                "risk_condition": bool(row["risk_condition"]),
                "hs300_below_ma250": (
                    None if row["hs300_below_ma250"] is None else bool(row["hs300_below_ma250"])
                ),
                "cash_weight": row["cash_weight"],
                "is_rebalance": bool(row["is_rebalance"]),
                "reason": row["reason"],
                "reason_text": reason_text(row["reason"]),
                "open": float(idx_row["open"]),
                "close": float(idx_row["close"]),
                "low": float(idx_row["low"]),
                "high": float(idx_row["high"]),
                "ma250": ma250,
                "quadrant": _state_of(row),
            }
        )
    return out


def _attach_tooltip_data(
    conn: sqlite3.Connection,
    rows: Sequence[dict[str, Any]],
    start: str,
    end: str,
) -> dict[str, Any]:
    positions = conn.execute(
        "SELECT date, code, name, weight FROM allweather_position_daily "
        "WHERE date BETWEEN ? AND ? ORDER BY date, weight DESC",
        (start, end),
    ).fetchall()
    pnl = conn.execute(
        "SELECT date, code, day_return, contribution FROM allweather_pnl_daily "
        "WHERE date BETWEEN ? AND ?",
        (start, end),
    ).fetchall()
    pnl_map = {
        (str(row["date"])[:10], str(row["code"])): (row["day_return"], row["contribution"])
        for row in pnl
    }
    by_date: dict[str, list[list[Any]]] = {}
    names: dict[str, str | None] = {}
    for row in positions:
        day = str(row["date"])[:10]
        code = str(row["code"])
        names[code] = row["name"]
        day_return, contribution = pnl_map.get((day, code), (None, None))
        by_date.setdefault(day, []).append([code, row["weight"], day_return, contribution])
    return {
        "names": names,
        "holdings": [by_date.get(str(row["date"]), []) for row in rows],
        "cash_weight": [row["cash_weight"] for row in rows],
        "portfolio_state": [row["state"] for row in rows],
        "is_rebalance": [row["is_rebalance"] for row in rows],
        "reason_text": [row["reason_text"] for row in rows],
        "risk_condition": [row["risk_condition"] for row in rows],
    }


def _pure_attack_2026(conn: sqlite3.Connection) -> dict[str, float]:
    from app.finance.allweather.data.facts import FactsRepository
    from app.finance.allweather.data.store import load_checkpoint
    from app.finance.allweather.engine.models import MacroDay
    from app.finance.allweather.engine.step import step_day

    state = load_checkpoint(conn, "2025-12-08")
    if state is None or state.date != "2025-12-05" or state.state != "attack":
        raise ValueError("2026 纯进攻需要 2025-12-05 的全天候进攻断点")
    base_nav = state.nav
    repo = FactsRepository(conn)
    out = {"2025-12-05": 100.0}
    for day in repo.trading_days("2025-12-08", "2026-11-12"):
        facts = repo.load_day(day, state)
        macro = facts.macro
        bull = (
            replace(macro, risk_condition=False)
            if macro is not None
            else MacroDay(date=day, risk_condition=False)
        )
        result = step_day(state, replace(facts, macro=bull))
        state = result.state_after
        out[day] = 100.0 * result.nav / base_nav
    return out


def _gated_2024(rows: Sequence[dict[str, Any]], nav: Sequence[float | None]) -> list[float]:
    values = [100.0]
    for index in range(1, len(rows)):
        previous = rows[index - 1]
        gate_on = previous["hs300_below_ma250"] is False
        attack_on = previous["state"] == "attack"
        before = nav[index - 1]
        current = nav[index]
        daily = (
            current / before - 1.0
            if gate_on and attack_on and before and current is not None
            else 0.0
        )
        values.append(values[-1] * (1.0 + daily))
    return values


def _regime_switches(rows: Sequence[dict[str, Any]]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    previous: bool | None = None
    for row in rows:
        current = bool(row["risk_condition"])
        if previous is not None and current != previous:
            out.append({"date": row["date"], "type": "bear" if current else "bull"})
        previous = current
    return out


def _window_payload(
    rows: Sequence[dict[str, Any]],
    series: list[dict[str, Any]],
    tooltip: dict[str, Any],
    **extra: Any,
) -> Window:
    payload: Window = {
        "start": rows[0]["date"],
        "end": rows[-1]["date"],
        "dates": [row["date"] for row in rows],
        "ohlc": [[row["open"], row["close"], row["low"], row["high"]] for row in rows],
        "close": [row["close"] for row in rows],
        "ma250": [row["ma250"] for row in rows],
        "breadth60": [row["breadth60"] for row in rows],
        "threshold": next(
            (row["threshold"] for row in rows if row["threshold"] is not None), 0.30
        ),
        "states": [row["quadrant"] for row in rows],
        "series": series,
        **tooltip,
    }
    payload.update(extra)
    return payload


def _build_2026(
    conn: sqlite3.Connection,
    index: dict[str, tuple[dict[str, Any], float | None]],
) -> Window:
    start, end = "2025-12-05", "2026-11-12"
    rows = _load_window(conn, index, start, end)
    dates = [row["date"] for row in rows]
    nav = _normalise([row["nav"] for row in rows])
    pure = _pure_attack_2026(conn)
    attack_values = [pure[day] for day in dates]
    hs300 = _normalise([row["close"] for row in rows])
    early = [day for day in dates if day < "2026-07-17"]
    mismatches = [
        day for day in early if abs(attack_values[dates.index(day)] - nav[dates.index(day)]) > 1e-6
    ]
    if mismatches:
        raise ValueError(f"纯进攻与全天候在 2026-07-17 之前不一致: {mismatches[:3]}")
    switch = "2026-07-17"
    attack_md = _max_drawdown(dates, attack_values)
    nav_md = _max_drawdown(dates, nav)
    attack_after = _return_from(dates, attack_values, switch)
    nav_after = _return_from(dates, nav, switch)
    gap = abs((attack_after or 0.0) - (nav_after or 0.0))
    tooltip = _attach_tooltip_data(conn, rows, start, end)
    return _window_payload(
        rows,
        [
            {
                "key": "allweather",
                "name": "全天候",
                "color": "#1677ff",
                "dashed": False,
                "values": nav,
            },
            {
                "key": "attack",
                "name": "纯进攻",
                "color": "#fa541c",
                "dashed": True,
                "values": attack_values,
            },
            {
                "key": "hs300",
                "name": "沪深300 归一",
                "color": "#8c8c8c",
                "dashed": False,
                "values": hs300,
            },
        ],
        tooltip,
        key="2026",
        title="2026 行情：K 线与策略净值（起点=100）",
        marks=[
            {"date": switch, "label": "切防御", "color": "#1677ff", "position": "top"},
        ],
        longest_episode=None,
        regime_switches=[],
        stats=[
            {
                "label": "纯进攻最大回撤",
                "value": _fmt_pct(attack_md["value"]),
                "suffix": f"{attack_md['peak']} → {attack_md['trough']}",
            },
            {
                "label": "全天候最大回撤",
                "value": _fmt_pct(nav_md["value"]),
                "suffix": f"{nav_md['peak']} → {nav_md['trough']}",
            },
            {
                "label": "切防御后 · 纯进攻",
                "value": _fmt_pct(attack_after),
                "suffix": "07-17 → 11-12",
            },
            {
                "label": "切防御后 · 全天候",
                "value": _fmt_pct(nav_after),
                "suffix": "07-17 → 11-12",
            },
        ],
        caption=(
            "蜡烛 = 沪深300 日线（归一，起点=100）；K 线与策略净值同轴；"
            "纯进攻 = 从 2025-12-05 当前持仓出发、强制保持进攻；背景色 = 宏观四象限。"
        ),
        note=(
            f"2026-07-17 之前纯进攻与全天候完全重合；切防御后，纯进攻比全天候多跌 {gap:.1f} 个百分点。"
        ),
    )


def _build_2024(
    conn: sqlite3.Connection,
    index: dict[str, tuple[dict[str, Any], float | None]],
) -> Window:
    start, end = "2024-01-02", "2024-12-31"
    rows = _load_window(conn, index, start, end)
    dates = [row["date"] for row in rows]
    nav = _normalise([row["nav"] for row in rows])
    gated = _gated_2024(rows, nav)
    year = _return_from(dates, nav, start)
    gated_year = _return_from(dates, gated, start)
    decline = _segment_return(dates, nav, "2024-08-02", "2024-09-13")
    rally = _segment_return(dates, nav, "2024-09-13", "2024-10-08")
    gated_rally = _segment_return(dates, gated, "2024-09-13", "2024-10-08")
    tooltip = _attach_tooltip_data(conn, rows, start, end)
    return _window_payload(
        rows,
        [
            {
                "key": "allweather",
                "name": "全天候",
                "color": "#1677ff",
                "dashed": False,
                "values": nav,
            },
            {
                "key": "gated",
                "name": "空仓转进攻（年线）",
                "color": "#8c8c8c",
                "dashed": True,
                "values": gated,
            },
        ],
        tooltip,
        key="2024",
        title="2024 行情：空仓转进攻与全天候（起点=100）",
        marks=[
            {
                "date": "2024-09-13",
                "label": "反转起点",
                "color": "#cf1322",
                "position": "bottom",
            },
            {
                "date": "2024-09-26",
                "label": "年线转多",
                "color": "#1677ff",
                "position": "top",
            },
        ],
        longest_episode=None,
        regime_switches=[],
        stats=[
            {
                "label": "2024 全年 · 空仓转进攻",
                "value": _fmt_pct(gated_year),
                "suffix": "01-02 → 12-31",
            },
            {
                "label": "2024 全年 · 全天候",
                "value": _fmt_pct(year),
                "suffix": "01-02 → 12-31",
            },
            {
                "label": "反转段 · 空仓转进攻",
                "value": _fmt_pct(gated_rally),
                "suffix": "09-13 → 10-08",
            },
            {
                "label": "反转段 · 全天候",
                "value": _fmt_pct(rally),
                "suffix": "09-13 → 10-08",
            },
        ],
        caption=(
            "蜡烛 = 沪深300 日线（归一，起点=100）；空仓转进攻 = 年线未转多时持币，"
            "转多且产品回到进攻后接回；背景色 = 宏观四象限。"
        ),
        note=(
            f"空仓在年线转多前是 0.0%；2024-09-26 年线转多、09-27 接回进攻。"
            f"全天候下跌段 {_fmt_pct(decline)}，反转段 {_fmt_pct(rally)}。"
        ),
    )


def _build_2021_2024(
    conn: sqlite3.Connection,
    index: dict[str, tuple[dict[str, Any], float | None]],
) -> Window:
    start, end = "2021-02-01", "2024-12-31"
    rows = _load_window(conn, index, start, end)
    dates = [row["date"] for row in rows]
    nav = _normalise([row["nav"] for row in rows])
    hs300 = _normalise([row["close"] for row in rows])
    year = _return_from(dates, nav, start)
    hs_year = _return_from(dates, hs300, start)
    nav_md = _max_drawdown(dates, nav)
    hs_md = _max_drawdown(dates, hs300)
    risk = _episodes([row["risk_condition"] for row in rows])
    short = sum(1 for _, _, days in risk if days <= 2)
    defense_entries = 0
    previous: str | None = None
    for row in rows:
        if row["state"] == "defense" and previous != "defense":
            defense_entries += 1
        previous = row["state"]
    defense_days = sum(1 for row in rows if row["state"] == "defense")
    sw = _regime_switches(rows)
    longest = max(risk, key=lambda item: item[2]) if risk else None
    longest_episode = (
        {
            "start": dates[int(longest[0])],
            "end": dates[int(longest[1])],
            "days": longest[2],
            "label": f"最长一次 {longest[2]} 天",
        }
        if longest
        else None
    )
    tooltip = _attach_tooltip_data(conn, rows, start, end)
    return _window_payload(
        rows,
        [
            {
                "key": "allweather",
                "name": "全天候",
                "color": "#1677ff",
                "dashed": False,
                "values": nav,
            }
        ],
        tooltip,
        key="2021-2024",
        title="2021–2024：反复的熊牛（起点=100）",
        marks=[
            {
                "date": "2021-09-29",
                "label": "第一次触发",
                "color": "#cf1322",
                "position": "top",
            },
            {"date": "2024-09-24", "label": "反转", "color": "#1677ff", "position": "bottom"},
        ],
        longest_episode=longest_episode,
        regime_switches=sw,
        stats=[
            {
                "label": "风险条件触发",
                "value": f"{len(risk)} 次",
                "suffix": f"{short} 次仅 1–2 天",
            },
            {
                "label": "实际防御切换",
                "value": f"{defense_entries} 次",
                "suffix": f"防御天数 {defense_days}",
            },
            {
                "label": "2021–2024 · 全天候",
                "value": _fmt_pct(year),
                "suffix": f"最大回撤 {_fmt_pct(nav_md['value'])}",
            },
            {
                "label": "2021–2024 · 沪深300",
                "value": _fmt_pct(hs_year),
                "suffix": f"最大回撤 {_fmt_pct(hs_md['value'])}",
            },
        ],
        caption=(
            "蜡烛 = 沪深300 日线（归一，起点=100）；全天候同轴；背景色 = 宏观四象限；"
            f"细竖线 = 每次牛熊切换（{len(sw)} 次）；虚线框 = 最长一次防御区间。"
        ),
        note=(
            f"牛熊不是一次开关；{len(risk)} 次风险触发中 {short} 次只持续 1–2 天，"
            f"规则把噪声压缩成 {defense_entries} 次实际防御切换。"
        ),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="生成市场课静态教学数据")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    index = _load_index(conn, "2026-11-12")
    windows = {
        "2026": _build_2026(conn, index),
        "2024": _build_2024(conn, index),
        "2021-2024": _build_2021_2024(conn, index),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps({"windows": windows}, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    print(f"wrote {args.out}")
    for key, window in windows.items():
        print(f"  {key}: {len(window['dates'])} days, stats={window['stats']}")


if __name__ == "__main__":
    main()
