"""宏观历史序列（图表用）。"""

from __future__ import annotations

from typing import Any

from app.finance.macro import regime as macro_regime


def macro_history(
    conn: Any,
    start: str | None = None,
    end: str | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if start:
        clauses.append("signal_date >= ?")
        params.append(start)
    if end:
        clauses.append("signal_date <= ?")
        params.append(end)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    macro_rows = conn.execute(
        "SELECT signal_date, hs300_close, hs300_ma250, hs300_below_ma250, breadth60, "
        "breadth_threshold, risk_condition, ret1_valid, ret1_up, ret1_down, ret1_flat, "
        "ret1_up_ratio, ret1_down_ratio, ret1_flat_ratio, median_ret1, "
        "up_ratio_ma10, hs300_vol20, theme_share_growth20 "
        f"FROM fact_macro_daily {where} ORDER BY signal_date",
        params,
    ).fetchall()
    ohlc = {
        str(row["date"])[:10]: dict(row)
        for row in conn.execute(
            "SELECT date, open, high, low, close FROM index_daily WHERE code='000300' ORDER BY date"
        )
    }
    out: list[dict[str, Any]] = []
    for row in macro_rows:
        day = str(row["signal_date"])[:10]
        bar = ohlc.get(day)
        if not bar or bar.get("close") is None:
            continue
        out.append(
            {
                "date": day,
                "open": bar.get("open"),
                "high": bar.get("high"),
                "low": bar.get("low"),
                "close": bar["close"],
                "ma250": row["hs300_ma250"],
                "breadth60": row["breadth60"],
                "threshold": row["breadth_threshold"],
                "risk": bool(row["risk_condition"]),
                "regime": macro_regime.macro_regime(
                    row["hs300_below_ma250"], row["breadth60"], row["breadth_threshold"]
                ),
                "ret1_valid": row["ret1_valid"],
                "ret1_up": row["ret1_up"],
                "ret1_down": row["ret1_down"],
                "ret1_flat": row["ret1_flat"],
                "ret1_up_ratio": row["ret1_up_ratio"],
                "up_ratio_ma10": (
                    row["up_ratio_ma10"] if "up_ratio_ma10" in row.keys() else None
                ),
                "ret1_down_ratio": row["ret1_down_ratio"],
                "ret1_flat_ratio": row["ret1_flat_ratio"],
                "median_ret1": row["median_ret1"],
                "hs300_vol20": row["hs300_vol20"] if "hs300_vol20" in row.keys() else None,
                "theme_share_growth20": (
                    row["theme_share_growth20"]
                    if "theme_share_growth20" in row.keys()
                    else None
                ),
            }
        )
    return out
