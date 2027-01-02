"""dejavu 日检工具（只读研究）：回答"今天某只 ETF 的涨/弹，是不是机器演的"。

两问两答：
① 市场开关：该日是否"危险区普涨反弹日"（risk_condition=1 且 ret1_up_ratio≥85%）——查主库/生产库；
② 质地仪表：目标票当日 dejavu（腾讯分钟线现算，close 近似 VWAP）在其自身两年分布中的分位。
   历史分布来自 research_intraday.duckdb 的 dejavu_full（档案口径，截至档案末日）。

警报语义（来自 3.6 万笔全市场回测）：普涨反弹日 + 分位>90% → 反弹是同质化重演，胜率 29%，不追。
运行：cd backend && .venv/bin/python scripts/research_dejavu_check.py 512800 512410 517900 [code...]
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import urllib.request
import warnings

import duckdb
import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
RESEARCH_DB = os.path.abspath(os.environ.get("PENTAD_RESEARCH_DB", "../data/research_intraday.duckdb"))
PENTAD_DB = os.environ.get("PENTAD_DB", "../data/dailyscope.db")
EPS2 = 0.75 ** 2


def fetch_minutes(sym: str) -> list:
    url = f"https://ifzq.gtimg.cn/appstock/app/kline/mkline?param={sym},m1,,1200"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return json.load(urllib.request.urlopen(req, timeout=20))["data"][sym]["m1"]


def day_dejavu(bars: list) -> float:
    """bars: [time, o, c, h, l, vol, ...]，close 近似 VWAP；每半日独立起算（无跨午休 bug）。"""
    px = np.array([float(b[2]) for b in bars])
    vol = np.array([float(b[5]) for b in bars])
    r = np.full(len(px) - 1, np.nan)
    v = np.full(len(px) - 1, np.nan)
    for a, b in ((5, 115), (125, 235)):
        b = min(b, len(px))
        for t in range(a + 1, b):
            p0, p1, vt = px[t - 1], px[t], vol[t]
            if p0 > 0 and p1 > 0 and vt > 0:
                r[t - 1] = np.log(p1 / p0)
                v[t - 1] = np.log(vt)
    ok = np.isfinite(r) & np.isfinite(v)
    if ok.sum() < 80:
        return np.nan
    rr, vv = r[ok], v[ok]
    if rr.std() <= 0 or vv.std() <= 0:
        return np.nan
    z = np.full((len(r), 2), np.inf)
    z[:, 0] = np.where(ok, (r - rr.mean()) / rr.std(), np.inf)
    z[:, 1] = np.where(ok, (v - vv.mean()) / vv.std(), np.inf)
    m = len(r)
    similar = repeated = 0
    tt = np.arange(m)
    for lag in range(3, m):
        dz = z[:m - lag] - z[lag:]
        with np.errstate(invalid="ignore"):
            hl = (dz * dz).sum(axis=1) <= EPS2
        similar += int(hl.sum())
        last_zero = np.maximum.accumulate(np.where(~hl, tt[:m - lag], -1))
        runlen = tt[:m - lag] - last_zero
        repeated += int(np.sum(np.where(hl & (runlen == 3), 3, (hl & (runlen > 3)).astype(int))))
    return repeated / similar if similar else np.nan


def main() -> None:
    codes = sys.argv[1:] or ["512800"]
    db = sqlite3.connect(f"file:{PENTAD_DB}?mode=ro", uri=True)
    macro = pd.read_sql(
        "SELECT signal_date, ret1_up_ratio, breadth60, risk_condition FROM fact_macro_daily "
        "ORDER BY signal_date DESC LIMIT 5", db)
    db.close()
    print("近 5 个已结算日（主库）：")
    for _, r in macro.iloc[::-1].iterrows():
        pulse = r["risk_condition"] == 1 and r["ret1_up_ratio"] >= 0.85
        print(f"  {r['signal_date']}  危险区={bool(r['risk_condition'])}  上涨占比={r['ret1_up_ratio']*100:.1f}%"
              f"  breadth60={r['breadth60']*100:.1f}%  {'← 普涨反弹日' if pulse else ''}")

    rc = duckdb.connect(RESEARCH_DB, read_only=True)
    hist = {code: rc.execute(
        f"SELECT ratio FROM dejavu_full WHERE code='{code}' AND trade_date >= "
        "(SELECT max(trade_date) FROM dejavu_full) - INTERVAL 730 DAY").df()["ratio"].tolist()
        for code in codes}
    last_arch = rc.execute("SELECT max(trade_date) FROM dejavu_full").fetchone()[0]
    rc.close()
    print(f"\n档案历史分布截至 {last_arch}；当日值来自腾讯分钟线（close≈VWAP，口径略偏）：")
    for code in codes:
        sym = ("sh" if code.startswith("5") else "sz") + code
        try:
            bars = fetch_minutes(sym)
        except Exception as e:
            print(f"  {code}: 拉取失败 {e}")
            continue
        days = sorted({b[0][:8] for b in bars})
        for d in days:
            sel = [b for b in bars if b[0].startswith(d)]
            if len(sel) < 200:
                continue  # 半日数据不算全天因子
            f = day_dejavu(sel)
            if not np.isfinite(f):
                continue
            h = np.array(hist[code]) if hist[code] else np.array([])
            pct = (h < f).mean() * 100 if len(h) > 100 else np.nan
            tag = "★机械反弹警报区" if pct > 90 else ("异质流(高赔率区)" if pct < 33 else "")
            print(f"  {code} {d[:4]}-{d[4:6]}-{d[6:]}  dejavu={f:.3f}  "
                  f"两年分位={pct:.0f}%  (n={len(h)})  {tag}")


if __name__ == "__main__":
    main()
