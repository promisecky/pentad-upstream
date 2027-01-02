"""「似曾相识」因子全市场重建（只读研究，批量矩阵化）。

与 research_dejavu_factor.py 同口径（VWAP 收益+对数量 z-score、距离≤0.75、连续重复占比），
但按 code 把全部交易日堆成 (D,240,2) 张量、逐 lag 广播计算，Python 循环次数从"天×lag"降到"code×lag"。
标的 = 主库 is_equity_etf 权益池 ∩ 分钟档案覆盖（约 1200 只）。
输出：research_intraday.duckdb 表 dejavu_full(code, trade_date, ratio, f5)。
运行：cd backend && .venv/bin/python scripts/research_dejavu_full.py
"""
from __future__ import annotations

import os
import sqlite3
import sys

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.finance.classification_api import is_equity_etf  # noqa: E402

MINUTES_DB = os.environ.get(
    "PENTAD_MINUTES_DB", "/Users/huangcheng/Desktop/workspace/pentad-minutes/etf_minute.duckdb")
PENTAD_DB = os.environ.get("PENTAD_DB", "../data/dailyscope.db")
RESEARCH_DB = os.path.abspath(os.environ.get("PENTAD_RESEARCH_DB", "../data/research_intraday.duckdb"))

EPS2 = np.float32(0.75 ** 2)
PRICE_TOL = 0.01
N = 240


def equity_universe() -> set[str]:
    conn = sqlite3.connect(f"file:{PENTAD_DB}?mode=ro", uri=True)
    rows = conn.execute(
        "SELECT e.code, e.fund_type, e.name, c.category FROM etfs e "
        "LEFT JOIN etf_category c ON c.code=e.code WHERE e.status='active'").fetchall()
    conn.close()
    return {c for c, ft, nm, cat in rows if is_equity_etf(ft, cat, nm)}


def compute_code(df: pd.DataFrame) -> pd.DataFrame:
    """df: code 全部分钟行 → 日频 dejavu ratio（批量矩阵化）。"""
    df["slot"] = np.where(df["bar_time"].dt.hour < 12,
                          df["bar_time"].dt.hour * 60 + df["bar_time"].dt.minute - 570,
                          120 + df["bar_time"].dt.hour * 60 + df["bar_time"].dt.minute - 780)
    df = df[(df["slot"] >= 0) & (df["slot"] < N)]
    wide = {}
    for col in ("vol", "amount", "low", "high", "close"):
        wide[col] = df.pivot_table(index="trade_date", columns="slot",
                                   values=col, aggfunc="last").reindex(columns=range(N))
    dates = wide["vol"].index
    for col in wide:  # 各列对齐到 vol 的日索引（amount 全 NaN 的票 pivot 会丢行）
        wide[col] = wide[col].reindex(dates)
    vol = wide["vol"].to_numpy(np.float32)
    close = wide["close"].to_numpy(np.float32)
    amt = wide["amount"].to_numpy(np.float32)
    # amount 缺失（腾讯 m1 无分钟成交额）→ 用 vol×close 回填，等价 close≈VWAP 口径
    amt = np.where(np.isfinite(amt), amt, vol * close)
    lo = wide["low"].to_numpy(np.float32)
    hi = wide["high"].to_numpy(np.float32)
    keep = (np.isfinite(vol).sum(axis=1) >= 225)
    vol, amt, lo, hi = vol[keep], amt[keep], lo[keep], hi[keep]
    dates = dates[keep]
    if len(dates) == 0:
        return pd.DataFrame()
    with np.errstate(divide="ignore", invalid="ignore"):
        vw = amt / vol
    # 半日违规：量额只一项为0 或 VWAP 越界 → 该半日全废
    bad = np.zeros((len(dates), 2), dtype=bool)
    for k, (a, b) in enumerate(((0, 120), (120, 240))):
        sv, sa, sw = vol[:, a:b], amt[:, a:b], vw[:, a:b]
        one_zero = (np.nan_to_num(sv) == 0) != (np.nan_to_num(sa) == 0)
        fin = np.isfinite(sw)
        oob = fin & ((sw < np.nan_to_num(lo[:, a:b], nan=np.inf) * (1 - PRICE_TOL))
                     | (sw > np.nan_to_num(hi[:, a:b], nan=0) * (1 + PRICE_TOL)))
        bad[:, k] = one_zero.any(axis=1) | oob.any(axis=1)
    # r/v 状态（窗口=各半日去首尾5分钟；r 需 vw[t]、vw[t-1] 均有效）
    r = np.full((len(dates), N - 1), np.nan, dtype=np.float32)
    v = np.full((len(dates), N - 1), np.nan, dtype=np.float32)
    for k, (a, b) in enumerate(((5, 115), (125, 235))):
        good = ~bad[:, k]
        if not good.any():
            continue
        for t in range(a + 1, b):
            p0, p1 = vw[good, t - 1], vw[good, t]
            vt = vol[good, t]
            ok = np.isfinite(p0) & np.isfinite(p1) & (p0 > 0) & (p1 > 0) & (vt > 0)
            idx = np.flatnonzero(good)
            r[idx, t - 1] = np.where(ok, np.log(np.where(ok, p1, 1) /
                                                np.where(ok, p0, 1)), np.nan).astype(np.float32)
            v[idx, t - 1] = np.where(ok, np.log(np.where(ok, vt, 1)), np.nan).astype(np.float32)
    okmask = np.isfinite(r) & np.isfinite(v)
    # 半日资格：至少一个半日有效≥80
    half_ok = (okmask[:, 4:114].sum(axis=1) >= 80) | (okmask[:, 124:234].sum(axis=1) >= 80)
    mu_r = np.nanmean(np.where(okmask, r, np.nan), axis=1, keepdims=True)
    mu_v = np.nanmean(np.where(okmask, v, np.nan), axis=1, keepdims=True)
    with np.errstate(invalid="ignore"):
        sd_r = np.nanstd(r, axis=1, keepdims=True)
        sd_v = np.nanstd(v, axis=1, keepdims=True)
    qual = half_ok & np.isfinite(sd_r[:, 0]) & np.isfinite(sd_v[:, 0]) \
        & (sd_r[:, 0] > 0) & (sd_v[:, 0] > 0)
    zr = np.where(okmask & qual[:, None], (r - mu_r) / np.where(sd_r > 0, sd_r, 1), np.inf)
    zv = np.where(okmask & qual[:, None], (v - mu_v) / np.where(sd_v > 0, sd_v, 1), np.inf)
    Z = np.stack([zr, zv], axis=2)  # (D, 239, 2)
    m = Z.shape[1]
    similar = np.zeros(Z.shape[0], dtype=np.int64)
    repeated = np.zeros(Z.shape[0], dtype=np.int64)
    tt = np.arange(m, dtype=np.int64)[None, :]
    for lag in range(3, m):
        dz = Z[:, :m - lag] - Z[:, lag:]
        with np.errstate(invalid="ignore"):
            hl = (dz * dz).sum(axis=2) <= EPS2
        similar += hl.sum(axis=1)
        last_zero = np.maximum.accumulate(np.where(~hl, tt[:, :m - lag], -1), axis=1)
        runlen = tt[:, :m - lag] - last_zero
        repeated += np.where(hl & (runlen == 3), 3, (hl & (runlen > 3)).astype(np.int64)).sum(axis=1)
    # 产品口径：档案内有分钟线的日子必有值——
    # 资格达标且有相似对 → 真实比值；其余（零相似对/有效分钟不足/停牌）→ 0（无观测到重演）。
    # 仅完全无分钟线的日子为 NaN（档案缺口，保持缺失）。
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.where(
            qual & (similar > 0), repeated / np.maximum(similar, 1), 0.0)
    return pd.DataFrame({"trade_date": dates, "ratio": ratio}).dropna()


def main() -> None:
    uni = equity_universe()
    mc = duckdb.connect(MINUTES_DB, read_only=True)
    codes = [r[0] for r in mc.execute(
        "SELECT DISTINCT code FROM minute_bars ORDER BY code").fetchall() if r[0] in uni]
    print(f"权益池 ∩ 分钟档案 = {len(codes)} 只", flush=True)
    out = duckdb.connect(RESEARCH_DB)
    out.execute("CREATE OR REPLACE TABLE dejavu_full(code VARCHAR, trade_date DATE, "
                "ratio DOUBLE, f5 DOUBLE)")
    buf, n = [], 0
    for i, code in enumerate(codes):
        df = mc.execute(f"""
            SELECT trade_date, bar_time, vol, amount, low, high FROM minute_bars
            WHERE code='{code}'
              AND (bar_time::TIME < TIME '11:30:00'
                   OR (bar_time::TIME >= TIME '13:00:00' AND bar_time::TIME < TIME '15:00:00'))
        """).df()
        if df.empty:
            continue
        res = compute_code(df)
        if res.empty:
            continue
        res["code"] = code
        buf.append(res)
        n += len(res)
        if (i + 1) % 100 == 0:
            print(f"  {i+1}/{len(codes)} 累计 {n:,} code-day", flush=True)
    mc.close()
    allrows = pd.concat(buf, ignore_index=True)
    allrows["trade_date"] = pd.to_datetime(allrows["trade_date"])
    allrows = allrows.sort_values(["code", "trade_date"])
    allrows["f5"] = allrows.groupby("code")["ratio"].transform(
        lambda s: s.rolling(5, min_periods=3).median().shift(1))
    out.register("allrows", allrows)
    out.execute("INSERT INTO dejavu_full SELECT code, trade_date, ratio::DOUBLE, "
                "f5::DOUBLE FROM allrows")
    print(out.execute("SELECT COUNT(*), MIN(trade_date), MAX(trade_date), COUNT(DISTINCT code), "
                      "MEDIAN(ratio), AVG(ratio) FROM dejavu_full").fetchone())


if __name__ == "__main__":
    main()
