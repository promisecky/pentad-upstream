"""Phase 1 分析层回填：宏观状态 + legacy core 因子快照。

只写新 fact_*/factor_* 表，不改变旧 fitted_* 与现有 API。等对账通过后，
再把 refresh_chain 切换为写新表。
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any, Callable

import pandas as pd

from data.store import analytics_repo
from domain.contracts import BREADTH_THRESHOLD

Progress = Callable[[int, int, str], None]


def _equity_codes(conn: sqlite3.Connection) -> set[str]:
    meta = pd.read_sql("SELECT code, name, fund_type FROM etfs", conn)
    equity = meta[meta.fund_type == "指数型-股票"].copy()
    bad = equity.name.fillna("").str.contains(
        "港|海外|QDII|纳斯达克|标普|恒生|日经|德国|法国|亚太|东南亚|黄金|国债|债", regex=True
    )
    return set(equity[~bad].code)


def rebuild_macro(conn: sqlite3.Connection, start: str = "2015-01-01", end: str | None = None) -> dict[str, Any]:
    analytics_repo.ensure_schema(conn)
    latest = conn.execute("SELECT MAX(date) FROM etf_daily").fetchone()[0]
    if not latest:
        return {"rows": 0}
    end = end or latest
    codes = _equity_codes(conn)
    # 只取 start 前约 320 个交易日做滚动窗口；这样增量刷新不会每次 pivot 2013 年至今。
    calendar = [
        str(row[0])
        for row in conn.execute(
            "SELECT date FROM trade_calendar WHERE date <= ? ORDER BY date",
            (start,),
        )
    ]
    data_start = (
        "2013-01-01"
        if start <= "2015-01-01"
        else calendar[max(0, len(calendar) - 321)] if calendar else "2013-01-01"
    )
    raw = pd.read_sql(
        "SELECT code, date, close FROM etf_daily WHERE date >= ? AND close > 0",
        conn,
        params=(data_start,),
    )
    raw["date"] = pd.to_datetime(raw.date)
    raw = raw[raw.code.isin(codes)]
    close = raw.pivot(index="date", columns="code", values="close").sort_index().ffill()
    # 只有当天真有 K 线的标的才进入广度分母；不能用 ffill 后的陈旧收盘无限计数。
    bar_mask = (
        raw.assign(_bar=1)
        .pivot(index="date", columns="code", values="_bar")
        .sort_index()
        .reindex(index=close.index, columns=close.columns)
        .fillna(0)
        .astype(bool)
    )
    ma60 = close.rolling(60).mean()
    valid = ma60.notna() & bar_mask
    breadth = ((close > ma60) & valid).sum(axis=1) / valid.sum(axis=1).replace(0, pd.NA)
    breadth = pd.to_numeric(breadth, errors="coerce").dropna()
    # 当日和前一交易日都必须有真实 K 线；停牌期间的陈旧收盘不能算成 0% 涨跌。
    ret1 = close.pct_change()
    ret1_valid = ret1.notna() & valid & bar_mask.shift(1, fill_value=False)
    ret1_up = ((ret1 > 0) & ret1_valid).sum(axis=1)
    ret1_down = ((ret1 < 0) & ret1_valid).sum(axis=1)
    ret1_flat = ((ret1 == 0) & ret1_valid).sum(axis=1)
    ret1_n = ret1_valid.sum(axis=1)
    ret1_median = ret1.where(ret1_valid).median(axis=1)

    idx = pd.read_sql(
        "SELECT date, close FROM index_daily WHERE code = '000300' AND date >= ?",
        conn,
        params=(data_start,),
    )
    idx["date"] = pd.to_datetime(idx.date)
    hs = idx.set_index("date").close.sort_index()
    hs_ma = hs.rolling(250).mean()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    rows = []
    for day, value in breadth.items():
        if day < pd.Timestamp(start) or day > pd.Timestamp(end):
            continue
        hs_close = hs.get(day)
        hs_ma250 = hs_ma.get(day)
        # 指数当日收盘未发布时不能落事实：缺数据不等于风险解除，等下一次重建再补。
        if pd.isna(hs_close):
            continue
        below = bool(pd.notna(hs_ma250) and hs_close < hs_ma250)
        valid_n = int(ret1_n.loc[day])
        up_n = int(ret1_up.loc[day])
        down_n = int(ret1_down.loc[day])
        flat_n = int(ret1_flat.loc[day])
        median_ret1 = ret1_median.loc[day]
        rows.append(
            {
                "signal_date": day.strftime("%Y-%m-%d"),
                "hs300_close": None if pd.isna(hs_close) else round(float(hs_close), 4),
                "hs300_ma250": None if pd.isna(hs_ma250) else round(float(hs_ma250), 4),
                "hs300_below_ma250": below,
                "breadth60": round(float(value), 4),
                "breadth_threshold": BREADTH_THRESHOLD,
                "risk_condition": bool(value < BREADTH_THRESHOLD and below),
                "ret1_valid": valid_n,
                "ret1_up": up_n,
                "ret1_down": down_n,
                "ret1_flat": flat_n,
                "ret1_up_ratio": round(up_n / valid_n, 6) if valid_n else None,
                "ret1_down_ratio": round(down_n / valid_n, 6) if valid_n else None,
                "ret1_flat_ratio": round(flat_n / valid_n, 6) if valid_n else None,
                "median_ret1": None if pd.isna(median_ret1) else round(float(median_ret1), 6),
                "generated_at": now,
            }
        )
    # 旧版本在指数缺失时写过 risk=false 的脏行；范围重建时一并清掉，避免继续被当成“风险解除”。
    with conn:
        conn.execute(
            "DELETE FROM fact_macro_daily WHERE signal_date BETWEEN ? AND ? AND hs300_close IS NULL",
            (start, str(end)[:10]),
        )
    return {"rows": analytics_repo.replace_macro(conn, rows), "start": start, "end": end}


def import_core_legacy(conn: sqlite3.Connection, start: str = "2015-01-01", end: str | None = None) -> dict[str, Any]:
    """把已有 fitted_daily_pick(core) 导入新 factor_core_daily，作为迁移对账基线。

    六因子明细等正式评分快照在 Phase 2 重算；这里明确标记 source='legacy'，
    避免把导入数据误当成新因子引擎产出。
    """
    analytics_repo.ensure_schema(conn)
    sql = (
        "SELECT p.signal_date, p.pick_rank, p.code, p.baseline_score, p.reason_json "
        "FROM fitted_daily_pick p WHERE p.bucket = 'core'"
    )
    params: list[Any] = []
    if start:
        sql += " AND p.signal_date >= ?"
        params.append(start)
    if end:
        sql += " AND p.signal_date <= ?"
        params.append(end)
    sql += " ORDER BY p.signal_date, p.pick_rank"
    rows = list(conn.execute(sql, params))
    grouped: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        grouped.setdefault(r["signal_date"], []).append(
            {
                "code": r["code"],
                "rank": r["pick_rank"],
                "score": r["baseline_score"],
                "eligible": True,
                "reason": {"legacy_reason_json": r["reason_json"]},
                "source": "legacy",
            }
        )
    total = 0
    for day, items in grouped.items():
        total += analytics_repo.replace_core(conn, day, items)
    return {"rows": total, "days": len(grouped)}


def rebuild(conn: sqlite3.Connection, start: str = "2015-01-01", end: str | None = None) -> dict[str, Any]:
    macro = rebuild_macro(conn, start=start, end=end)
    core = import_core_legacy(conn, start=start, end=end)
    return {"macro": macro, "core": core}
