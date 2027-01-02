"""「似曾相识」量价路径重复因子重建（只读研究，ETF 池）。

口径（复现方正多因子系列第 25 篇）：
1. 每分钟成交均价 P=A/V，对数收益 r=ln(P_t/P_{t-1})，对数量 v=ln(V_t)；
   上下午各 120 根，剔除首尾各 5 分钟（各剩 110）；A/V 只一项为 0 或 VWAP 越界(±1%)→剔除该半日；
2. 全天有效位置的 (r,v) 各自 z-score → 每分钟二维状态 X_t（无效位=inf，永不相似）；
3. 相隔 ≥3 分钟的两分钟欧氏距离 ≤0.75 记一对相似；沿同一 lag 连续相似即 streak，
   streak 首次到 3 计 3 对、之后每延伸一分钟计 1 对，得 repeated；
4. 日因子 = repeated / similar（要求至少一个半日有效分钟 ≥80 且存在相似对、两变量 std>0）；
5. 低频化：过去 5 日中位数（T-1 因果）。

标的池：宽基旗舰 + 主要行业 + 用户 2026-12 交易过的品种（约 30 只，控制算力）。
输出：research_intraday.duckdb 表 dejavu_daily(code, trade_date, ratio, f5)。
运行：cd backend && .venv/bin/python scripts/research_dejavu_factor.py
"""
from __future__ import annotations

import os

import duckdb
import numpy as np
import pandas as pd

MINUTES_DB = os.environ.get(
    "PENTAD_MINUTES_DB", "/Users/huangcheng/Desktop/workspace/pentad-minutes/etf_minute.duckdb")
RESEARCH_DB = os.path.abspath(os.environ.get("PENTAD_RESEARCH_DB", "../data/research_intraday.duckdb"))

EPS2 = 0.75 ** 2
PRICE_TOL = 0.01
CODES = [
    # 宽基旗舰
    "510300", "510050", "510500", "512100", "510330", "588000", "159915", "510180",
    # 行业/主题
    "512480", "159516", "512720", "512690", "512800", "512010", "512660", "515790",
    "512890", "515880", "512400", "512170", "159928", "512600", "515030", "512580",
    "511010", "511260",
    # 用户交易品种对应（名称近似代码）
    "515450", "159967", "510720", "512530", "561560", "159518",
]


def day_factor(mats: np.ndarray) -> float:
    """mats: (240,2) 的 (r,v) 状态，无效位=inf。返回连续重复占比；不合格返回 nan。"""
    r, v = mats[:, 0], mats[:, 1]
    ok = np.isfinite(r) & np.isfinite(v)
    # 半日资格：上午或下午至少一个半日有效分钟 ≥80
    if not any(ok[a:b].sum() >= 80 for a, b in ((5, 115), (125, 235))):
        return np.nan
    rr, vv = r[ok], v[ok]
    sr, sv = rr.std(), vv.std()
    if sr <= 0 or sv <= 0:
        return np.nan
    z = np.full_like(mats, np.inf)
    z[:, 0] = np.where(ok, (r - rr.mean()) / sr, np.inf)
    z[:, 1] = np.where(ok, (v - vv.mean()) / sv, np.inf)
    n = 240
    similar = repeated = 0
    for lag in range(3, n):
        dz = z[:n - lag] - z[lag:]
        hl = (dz * dz).sum(axis=1) <= EPS2
        similar += int(hl.sum())
        # 沿 i 的连续命中长度（run-length）向量化：t 处 run = t - 最近一个非命中位置
        t = np.arange(len(hl))
        last_zero = np.maximum.accumulate(np.where(~hl, t, -1))
        runlen = t - last_zero
        repeated += int(np.sum(np.where(hl & (runlen == 3), 3,
                                        np.where(hl & (runlen > 3), 1, 0))))
    return repeated / similar if similar else np.nan


def main() -> None:
    mc = duckdb.connect(MINUTES_DB, read_only=True)
    rows_all = []
    for code in CODES:
        df = mc.execute(f"""
            SELECT trade_date, bar_time, vol, amount, low, high
            FROM minute_bars WHERE code='{code}'
              AND (bar_time::TIME < TIME '11:30:00'
                   OR (bar_time::TIME >= TIME '13:00:00' AND bar_time::TIME < TIME '15:00:00'))
        """).df()
        if df.empty:
            continue
        df["slot"] = np.where(
            df["bar_time"].dt.hour < 12,
            df["bar_time"].dt.hour * 60 + df["bar_time"].dt.minute - 570,             # 09:30→0
            120 + df["bar_time"].dt.hour * 60 + df["bar_time"].dt.minute - 780,       # 13:00→120
        )
        df = df[(df["slot"] >= 0) & (df["slot"] < 240)]
        for d, g in df.groupby("trade_date"):
            if len(g) < 200:
                continue
            g = g.sort_values("slot")
            slot = g["slot"].to_numpy()
            if len(np.unique(slot)) != len(slot) or len(slot) < 225:
                continue
            vol = g["vol"].to_numpy(float)
            amt = g["amount"].to_numpy(float)
            lo = g["low"].to_numpy(float)
            hi = g["high"].to_numpy(float)
            with np.errstate(divide="ignore", invalid="ignore"):
                vw = amt / vol
            bad_half = [False, False]
            for k, (a, b) in enumerate(((0, 120), (120, 240))):
                seg_v, seg_a = vol[a:b], amt[a:b]
                seg_w = vw[a:b]
                one_zero = (seg_v == 0) != (seg_a == 0)
                oob = np.isfinite(seg_w) & ((seg_w < lo[a:b] * (1 - PRICE_TOL))
                                           | (seg_w > hi[a:b] * (1 + PRICE_TOL)))
                bad_half[k] = bool(one_zero.any() or oob.any())
            mats = np.full((240, 2), np.inf)
            prev = np.nan
            for k, (a, b) in enumerate(((5, 115), (125, 235))):
                if bad_half[k]:
                    continue
                for t in range(a, b):
                    w = vw[t]
                    if np.isfinite(prev) and np.isfinite(w) and w > 0 and vol[t] > 0:
                        mats[t, 0] = np.log(w / prev)
                        mats[t, 1] = np.log(vol[t])
                    prev = w if np.isfinite(w) else np.nan
            f = day_factor(mats)
            if np.isfinite(f):
                rows_all.append((code, d, f))
        print(f"  {code}: 累计 {len(rows_all):,} code-day", flush=True)
    mc.close()
    out = duckdb.connect(RESEARCH_DB)
    df = pd.DataFrame(rows_all, columns=["code", "trade_date", "ratio"])
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    df = df.sort_values(["code", "trade_date"])
    df["f5"] = df.groupby("code")["ratio"].transform(
        lambda s: s.rolling(5, min_periods=3).median().shift(1))
    out.execute("CREATE OR REPLACE TABLE dejavu_daily AS SELECT * FROM df")
    n = out.execute("SELECT COUNT(*), MIN(trade_date), MAX(trade_date), "
                    "COUNT(DISTINCT code) FROM dejavu_daily").fetchone()
    q = out.execute("SELECT quantile_cont(ratio,0.5), avg(ratio) FROM dejavu_daily").fetchone()
    print(f"dejavu_daily: {n[0]:,} 行，{n[1].date()} ~ {n[2].date()}，{n[3]} 只；"
          f"中位 {q[0]:.3f} 均值 {q[1]:.3f}")


if __name__ == "__main__":
    main()
