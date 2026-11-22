"""宏观总览：只读关键因子，不输出持仓/交易决策。

- 沪深300 OHLC + MA250 + breadth60 历史：来自 fact_macro_daily / index_daily；
- 当前 MA60 水位清单：复用 fact_macro_daily 同一权益 ETF 口径，计算每只 ETF 的
  close/MA60、偏离、1/5/20 日收益和主题；只作为热力图与观察清单。
"""

from __future__ import annotations

import statistics
import threading
import time
from typing import Any

import pandas as pd
from fastapi import APIRouter, HTTPException

from data.config import DB_PATH
from data.store.database import get_conn
from ops.analytics_backfill import _equity_codes
from services.scoring.descriptors import themes

router = APIRouter(prefix="/api/macro", tags=["macro"])

_CACHE_LOCK = threading.Lock()
_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_TTL_SEC = 60.0

# 主题归一: themes.theme_of 对认不出的名字会退回 ETF 前缀, 用于表格足够细;
# 热力图只保留可比较的粗分组, 其余并入"其他"。
_BROAD = {"沪深300", "中证A500", "中证A50", "中证500", "中证1000", "中证2000", "上证50", "A100"}
_GROUPS = {
    "科创", "创业板", "北证", "半导体", "医药", "消费", "新能源", "军工", "金融",
    "地产基建", "有色", "周期资源", "TMT", "红利", "风格", "农业", "公用事业", "高端制造",
}


def _group_theme(theme: str) -> str:
    if theme in _BROAD:
        return "宽基"
    return theme if theme in _GROUPS else "其他"


def _latest_macro(conn: Any) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM fact_macro_daily ORDER BY signal_date DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def _history(conn: Any) -> list[dict[str, Any]]:
    macro_rows = conn.execute(
        "SELECT signal_date, hs300_close, hs300_ma250, breadth60, breadth_threshold, risk_condition "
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
            }
        )
    return out


def _round(value: float | None) -> float | None:
    return None if value is None else round(float(value), 6)


def _pct_at(close: pd.Series, n: int) -> float | None:
    if len(close) <= n or close.iloc[-1 - n] is None or close.iloc[-1 - n] <= 0:
        return None
    return float(close.iloc[-1] / close.iloc[-1 - n] - 1)


def _snapshot(conn: Any, macro: dict[str, Any]) -> dict[str, Any]:
    as_of = str(macro["signal_date"])[:10]
    codes = _equity_codes(conn)
    meta = pd.read_sql("SELECT code, name FROM etfs", conn)
    names = meta.set_index("code")["name"].to_dict() if not meta.empty else {}

    raw = pd.read_sql(
        "SELECT code, date, close, volume FROM etf_daily "
        "WHERE date >= '2013-01-01' AND date <= ? AND close > 0 ORDER BY code, date",
        conn,
        params=(as_of,),
    )
    if raw.empty:
        return {
            "date": as_of,
            "value": macro.get("breadth60"),
            "computed_value": None,
            "threshold": macro.get("breadth_threshold"),
            "valid": 0,
            "above": 0,
            "below": 0,
            "ret5_up_ratio": None,
            "ret20_up_ratio": None,
            "median_ret5": None,
            "median_ret20": None,
            "etfs": [],
            "themes": [],
        }
    raw = raw[raw["code"].isin(codes)].copy()
    raw["date"] = pd.to_datetime(raw["date"])
    close = raw.pivot(index="date", columns="code", values="close").sort_index().ffill()
    volume = raw.pivot(index="date", columns="code", values="volume").sort_index()
    ma60 = close.rolling(60).mean()
    valid = ma60.iloc[-1].notna()
    last = close.iloc[-1]
    ma_last = ma60.iloc[-1]
    vol5 = volume.tail(5).mean()

    shares = pd.read_sql(
        "SELECT code, date, shares_yi FROM etf_shares WHERE date >= date(?, '-10 day') AND date <= ?",
        conn,
        params=(as_of, as_of),
    )
    shares_last: dict[str, float] = {}
    if not shares.empty:
        shares = shares.sort_values("date").groupby("code").tail(1)
        shares_last = {
            str(row.code): float(row.shares_yi)
            for row in shares.itertuples(index=False)
            if pd.notna(row.shares_yi)
        }

    rows: list[dict[str, Any]] = []
    for code in close.columns:
        if not bool(valid.get(code, False)):
            continue
        price = float(last[code])
        ma = float(ma_last[code])
        if not price or not ma:
            continue
        history = close[code]
        theme = themes.theme_of(names.get(str(code)))
        group = _group_theme(theme)
        amount = vol5.get(code)
        amount_yi = float(amount) * price / 1e8 if pd.notna(amount) else None
        aum_yi = shares_last.get(str(code), 0.0) * price if str(code) in shares_last else None
        rows.append(
            {
                "code": str(code),
                "name": names.get(str(code)),
                "theme": theme,
                "group": group,
                "close": round(price, 4),
                "ma60": round(ma, 4),
                "deviation": round(price / ma - 1, 6),
                "above": bool(price > ma),
                "ret1": _round(_pct_at(history, 1)),
                "ret5": _round(_pct_at(history, 5)),
                "ret20": _round(_pct_at(history, 20)),
                "amount_yi": round(amount_yi, 3) if amount_yi is not None else None,
                "aum_yi": round(aum_yi, 2) if aum_yi is not None else None,
            }
        )

    rows.sort(key=lambda row: (-float(row["deviation"]), row["code"]))
    above = sum(1 for row in rows if row["above"])
    valid_n = len(rows)
    ret5 = [row["ret5"] for row in rows if row["ret5"] is not None]
    ret20 = [row["ret20"] for row in rows if row["ret20"] is not None]
    theme_map: dict[str, dict[str, Any]] = {}
    for row in rows:
        item = theme_map.setdefault(
            row["group"],
            {"theme": row["group"], "valid": 0, "above": 0, "deviations": [], "ret5": []},
        )
        item["valid"] += 1
        item["above"] += 1 if row["above"] else 0
        item["deviations"].append(float(row["deviation"]))
        if row["ret5"] is not None:
            item["ret5"].append(float(row["ret5"]))
    theme_rows = []
    for item in theme_map.values():
        theme_rows.append(
            {
                "theme": item["theme"],
                "valid": item["valid"],
                "above": item["above"],
                "ratio": round(item["above"] / item["valid"], 6) if item["valid"] else None,
                "median_deviation": round(statistics.median(item["deviations"]), 6) if item["deviations"] else None,
                "median_ret5": round(statistics.median(item["ret5"]), 6) if item["ret5"] else None,
            }
        )
    theme_rows.sort(key=lambda item: (-item["valid"], item["theme"]))

    return {
        "date": as_of,
        "value": macro.get("breadth60"),
        "computed_value": round(above / valid_n, 6) if valid_n else None,
        "threshold": macro.get("breadth_threshold"),
        "valid": valid_n,
        "above": above,
        "below": valid_n - above,
        "ret5_up_ratio": round(sum(v > 0 for v in ret5) / len(ret5), 6) if ret5 else None,
        "ret20_up_ratio": round(sum(v > 0 for v in ret20) / len(ret20), 6) if ret20 else None,
        "median_ret5": round(statistics.median(ret5), 6) if ret5 else None,
        "median_ret20": round(statistics.median(ret20), 6) if ret20 else None,
        "etfs": rows,
        "themes": theme_rows,
    }


@router.get("/overview")
def overview() -> dict[str, Any]:
    """宏观总览：K线/MA250、breadth60、MA60 上方清单；不包含任何持仓或交易决策。"""
    conn = get_conn()
    macro = _latest_macro(conn)
    if macro is None:
        raise HTTPException(status_code=404, detail="尚无宏观快照，请先运行分析层回填")
    as_of = str(macro["signal_date"])[:10]
    key = f"{DB_PATH}:{as_of}"
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
        if hit is not None and time.time() - hit[0] < _CACHE_TTL_SEC:
            return hit[1]
    data = {
        "as_of": as_of,
        "macro": macro,
        "history": _history(conn),
        "breadth": _snapshot(conn, macro),
    }
    with _CACHE_LOCK:
        _CACHE[key] = (time.time(), data)
    return data
