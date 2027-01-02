"""「似曾相识」因子评估（只读研究）：四个检验。

① 脉冲日机制：危险区普涨日(up_ratio≥85%)的 dejavu 分档 × HS300 前瞻 5/20 日——
   验证"重复度高=跟风耗尽=该卖"是否成立（直接对应用户 12-29/30 的卖出操作）；
② 进攻确认：触底切换 75 笔交易 × 信号日 T-1 dejavu 分档；
③ 与频谱因子相关性：dejavu 和 band_ratio 是否测的同一件事（都是"重复"）；
④ 12 月叙事复盘：512480 在 2026-12 每个交易日的日因子及两年分位数（用户卖出日是否处于高位）。

运行：cd backend && .venv/bin/python scripts/research_dejavu_eval.py
"""
from __future__ import annotations

import os
import sqlite3

import duckdb
import numpy as np
import pandas as pd

RESEARCH_DB = os.path.abspath(os.environ.get("PENTAD_RESEARCH_DB", "../data/research_intraday.duckdb"))
PENTAD_DB = os.path.abspath(os.environ.get("PENTAD_DB", "../data/dailyscope.db"))
TRADES = "/tmp/bottom_switch_512480.csv"


def main() -> None:
    c = duckdb.connect(RESEARCH_DB, read_only=True)
    dj = c.execute("SELECT code, trade_date, ratio, f5 FROM dejavu_daily").df()
    dj["trade_date"] = pd.to_datetime(dj["trade_date"]).dt.date
    sp = c.execute("SELECT code, trade_date, band_ratio FROM spectral_daily").df()
    sp["trade_date"] = pd.to_datetime(sp["trade_date"]).dt.date
    c.close()

    mc = duckdb.connect(os.environ.get(
        "PENTAD_MINUTES_DB", "/Users/huangcheng/Desktop/workspace/pentad-minutes/etf_minute.duckdb"),
        read_only=True)
    hs = mc.execute("""
        SELECT trade_date, arg_max(close::DOUBLE, bar_time) AS close FROM minute_bars
        WHERE code='510300' GROUP BY 1 ORDER BY 1""").df()
    mc.close()
    hs["trade_date"] = pd.to_datetime(hs["trade_date"]).dt.date
    hs["fwd5"] = hs["close"].shift(-5) / hs["close"] - 1
    hs["fwd20"] = hs["close"].shift(-20) / hs["close"] - 1

    db = sqlite3.connect(f"file:{PENTAD_DB}?mode=ro", uri=True)
    macro = pd.read_sql(
        "SELECT signal_date AS trade_date, breadth60, ret1_up_ratio AS up_ratio, risk_condition "
        "FROM fact_macro_daily", db)
    db.close()
    macro["trade_date"] = pd.to_datetime(macro["trade_date"]).dt.date

    d300 = dj[dj["code"] == "510300"][["trade_date", "ratio", "f5"]]
    m = macro.merge(hs[["trade_date", "fwd5", "fwd20"]], on="trade_date").merge(d300, on="trade_date")

    print("=" * 62)
    print("① 危险区脉冲日 × dejavu(T-1) 分档 → HS300 前瞻收益")
    pulse = m[(m["risk_condition"] == 1) & (m["up_ratio"] >= 0.85)].dropna(subset=["f5", "fwd5"])
    other = m[(m["risk_condition"] == 1) & (m["up_ratio"] < 0.85)].dropna(subset=["f5", "fwd5"])
    print(f"  脉冲日 dejavu f5 中位 {pulse['f5'].median():.3f} vs 非脉冲危险日 {other['f5'].median():.3f}")
    if len(pulse) >= 9:
        pulse = pulse.assign(tier=pd.qcut(pulse["f5"], 3, labels=["低", "中", "高"]))
        g = pulse.groupby("tier", observed=True).agg(
            n=("fwd5", "size"), fwd5=("fwd5", "mean"), fwd20=("fwd20", "mean"),
            f5=("f5", "mean")).round(4)
        print("  脉冲日内按重复度分档（前瞻均值）:")
        print(g.to_string())

    print("=" * 62)
    print("② 触底切换交易 × 512480 dejavu(T-1) 分档")
    t = pd.read_csv(TRADES)
    t["sig"] = pd.to_datetime(t["trade_date"]).dt.date
    f480 = dj[dj["code"] == "512480"].dropna(subset=["f5"]).sort_values("trade_date")
    dates, vals = f480["trade_date"].tolist(), f480["f5"].tolist()
    import bisect
    def prev_f5(sig):
        i = bisect.bisect_left(dates, sig)
        return vals[i - 1] if i > 0 else np.nan
    t["dj"] = t["sig"].map(prev_f5)
    t = t.dropna(subset=["dj"])
    if len(t) >= 9:
        t["tier"] = pd.qcut(t["dj"], 3, labels=["低", "中", "高"])
        print(t.groupby("tier", observed=True).agg(
            n=("ret", "size"), avg=("ret", "mean"), win=("ret", lambda x: (x > 0).mean()),
            broke=("broke", "mean"), dj=("dj", "mean")).round(4).to_string())

    print("=" * 62)
    print("③ dejavu vs 频谱 band_ratio（512480，日频）相关性")
    j = f480[["trade_date", "ratio"]].merge(
        sp[sp["code"] == "512480"][["trade_date", "band_ratio"]], on="trade_date")
    if len(j) > 30:
        print(f"  n={len(j)}  Pearson={j['ratio'].corr(j['band_ratio']):.3f}  "
              f"Spearman={j['ratio'].rank().corr(j['band_ratio'].rank()):.3f}")

    print("=" * 62)
    print("④ 2026-12 复盘：512480 日因子与两年分位（★=用户卖出日）")
    dec = dj[(dj["code"] == "512480") & (dj["trade_date"] >= pd.Timestamp("2026-12-01").date())]
    hist = dj[(dj["code"] == "512480") & (dj["trade_date"] < pd.Timestamp("2026-12-01").date())]
    hist = hist[hist["trade_date"] >= pd.Timestamp("2024-12-01").date()]
    sell_days = {"2026-12-25", "2026-12-29", "2026-12-30"}
    for _, row in dec.sort_values("trade_date").iterrows():
        d = row["trade_date"]
        pct = (hist["ratio"] < row["ratio"]).mean() * 100 if len(hist) else np.nan
        star = "★" if str(d) in sell_days else " "
        print(f"  {star}{d}  ratio={row['ratio']:.3f}  两年分位={pct:.0f}%")


if __name__ == "__main__":
    main()
