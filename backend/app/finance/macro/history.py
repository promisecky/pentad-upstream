"""宏观历史序列（图表用）。"""

from __future__ import annotations

from typing import Any

from app.finance.macro import regime as macro_regime


def macro_history(conn: Any) -> list[dict[str, Any]]:
    macro_rows = conn.execute(
        "SELECT signal_date, hs300_close, hs300_ma250, hs300_below_ma250, breadth60, "
        "breadth_threshold, risk_condition, ret1_valid, ret1_up, ret1_down, ret1_flat, "
        "ret1_up_ratio, ret1_down_ratio, ret1_flat_ratio, median_ret1 "
        "FROM fact_macro_daily ORDER BY signal_date"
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
                "ret1_down_ratio": row["ret1_down_ratio"],
                "ret1_flat_ratio": row["ret1_flat_ratio"],
                "median_ret1": row["median_ret1"],
            }
        )
    return out
