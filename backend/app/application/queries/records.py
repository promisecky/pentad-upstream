"""记录页只读读模型：全天候净值、回撤与宏观四象限输入。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.core.db import get_conn
from app.finance.allweather.data.store import history_revision
from app.finance.allweather.reasons import reason_text


def _date(value: str | None) -> str | None:
    if value in (None, ""):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError as exc:
        raise ValueError(f"invalid date: {value}") from exc


def _round(value: float | None, digits: int = 6) -> float | None:
    return None if value is None else round(value, digits)


def overview(start: str | None = None, end: str | None = None) -> dict[str, Any]:
    """区间内每个已有全天候状态的交易日一行。

    只读 allweather_state_daily + allweather_pnl_daily；回撤和沪深300相对净值
    在这里计算，并附带每日 ETF 贡献，方便记录页 hover / 区间归因。
    """
    start_day = _date(start)
    end_day = _date(end)
    if start_day and end_day and start_day > end_day:
        raise ValueError("start must be <= end")

    where: list[str] = []
    params: list[Any] = []
    if start_day:
        where.append("date >= ?")
        params.append(start_day)
    if end_day:
        where.append("date <= ?")
        params.append(end_day)
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    conn = get_conn()
    rows = conn.execute(
        "SELECT date, state, state_before, regime, is_rebalance, reason, nav, day_return, "
        " segment_return, closed_segment_return, cash_weight, overlay_exposure_start, "
        " overlay_exposure, overlay_vol20, theme_risk_multiplier, positions_count, macro_date, "
        " breadth60, breadth_threshold, up_ratio_ma10, hs300_close, hs300_ma250, hs300_below_ma250, "
        " risk_condition, data_status, rule_version, qfq_revision "
        f"FROM allweather_state_daily {clause} ORDER BY date",
        params,
    ).fetchall()

    first_nav = next((float(row["nav"]) for row in rows if row["nav"] is not None), None)
    first_hs300 = next(
        (float(row["hs300_close"]) for row in rows if row["hs300_close"] is not None), None
    )
    peak_nav: float | None = None
    peak_hs300: float | None = None
    items: list[dict[str, Any]] = []
    for row in rows:
        nav = float(row["nav"]) if row["nav"] is not None else None
        drawdown = None
        if nav is not None:
            peak_nav = nav if peak_nav is None else max(peak_nav, nav)
            drawdown = _round(nav / peak_nav - 1)

        hs300_close = float(row["hs300_close"]) if row["hs300_close"] is not None else None
        hs300_nav = None
        hs300_drawdown = None
        if hs300_close is not None and first_hs300:
            hs300_nav = _round(hs300_close / first_hs300)
            peak_hs300 = hs300_close if peak_hs300 is None else max(peak_hs300, hs300_close)
            hs300_drawdown = _round(hs300_close / peak_hs300 - 1)

        items.append(
            {
                "date": str(row["date"])[:10],
                "state": row["state"],
                "state_before": row["state_before"],
                "regime": row["regime"],
                "is_rebalance": bool(row["is_rebalance"]),
                "reason": row["reason"],
                "reason_text": reason_text(row["reason"]),
                "nav": nav,
                "day_return": row["day_return"],
                "segment_return": row["segment_return"],
                "closed_segment_return": row["closed_segment_return"],
                "drawdown": drawdown,
                "cash_weight": row["cash_weight"],
                "overlay_exposure_start": row["overlay_exposure_start"],
                "overlay_exposure": row["overlay_exposure"],
                "overlay_vol20": row["overlay_vol20"],
                "theme_risk_multiplier": row["theme_risk_multiplier"],
                "positions_count": int(row["positions_count"] or 0),
                "macro_date": str(row["macro_date"])[:10] if row["macro_date"] else None,
                "breadth60": row["breadth60"],
                "breadth_threshold": row["breadth_threshold"],
                "up_ratio_ma10": row["up_ratio_ma10"],
                "hs300_close": hs300_close,
                "hs300_ma250": row["hs300_ma250"],
                "hs300_below_ma250": (
                    None if row["hs300_below_ma250"] is None else bool(row["hs300_below_ma250"])
                ),
                "risk_condition": None if row["risk_condition"] is None else bool(row["risk_condition"]),
                "hs300_nav": hs300_nav,
                "hs300_drawdown": hs300_drawdown,
                "data_status": row["data_status"],
                "first_nav": first_nav,
            }
        )

    # first_nav 仅用于前端换算区间起点，不逐行重复。
    for item in items:
        item.pop("first_nav", None)

    # 每日 ETF 贡献：hover 和区间归因都直接消费，避免另发请求。
    pnl_by_date: dict[str, list[dict[str, Any]]] = {}
    if items:
        pnl_rows = conn.execute(
            "SELECT date, code, name, sleeve, weight_start, close_start, close_end, "
            " day_return, contribution, stale FROM allweather_pnl_daily "
            "WHERE date BETWEEN ? AND ? ORDER BY date, code",
            (items[0]["date"], items[-1]["date"]),
        ).fetchall()
        for row in pnl_rows:
            day = str(row["date"])[:10]
            pnl_by_date.setdefault(day, []).append(
                {
                    "code": str(row["code"]),
                    "name": row["name"],
                    "sleeve": row["sleeve"],
                    "weight_start": row["weight_start"],
                    "close_start": row["close_start"],
                    "close_end": row["close_end"],
                    "day_return": row["day_return"],
                    "contribution": row["contribution"],
                    "stale": bool(row["stale"]),
                }
            )
    for item in items:
        item["pnl"] = pnl_by_date.get(item["date"], [])

    latest = rows[-1] if rows else None
    return {
        "start": items[0]["date"] if items else start_day,
        "end": items[-1]["date"] if items else end_day,
        "start_nav": first_nav,
        "start_hs300": first_hs300,
        "count": len(items),
        "rows": items,
        "meta": {
            "latest_date": str(latest["date"])[:10] if latest is not None else None,
            "rule_version": latest["rule_version"] if latest is not None else None,
            "qfq_revision": latest["qfq_revision"] if latest is not None else None,
            "history_revision": history_revision(conn),
        },
    }
