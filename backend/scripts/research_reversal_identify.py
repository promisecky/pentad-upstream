# -*- coding: utf-8 -*-
"""防御"被刺日"与真反转识别（只读研究，因果口径）。

事件：引擎 state=defense 且当日全市场普涨（fact_macro_daily.ret1_up_ratio≥0.70）。
标签：此后 30 个交易日内引擎是否转攻（state=attack）→ 真反转；否则 → 脉冲消退。
特征（事件当日已知，无未来函数）：breadth60 及其 5 日变化、up_ratio、up_ratio_ma10、
HS300 距 MA250 / 距 60 日前底、成交额 20 日均比、宽基旗舰 20 日份额增长、市场级 dejavu 分位。
输出：整体被刺频率、P(真反转|特征桶)、真反转场景下防御转攻的滞后天数与滞后成本。

运行：cd backend && .venv/bin/python scripts/research_reversal_identify.py
"""
from __future__ import annotations

import os
import sqlite3

import duckdb
import numpy as np
import pandas as pd

PENTAD_DB = os.environ.get("PENTAD_DB", "../data/dailyscope.db")
RESEARCH_DB = os.path.abspath(os.environ.get("PENTAD_RESEARCH_DB", "../data/research_intraday.duckdb"))
HORIZON = 30


def main() -> None:
    conn = sqlite3.connect(f"file:{PENTAD_DB}?mode=ro", uri=True)
    st = pd.read_sql(
        "SELECT date, state, reason FROM allweather_state_daily ORDER BY date", conn)
    macro = pd.read_sql(
        "SELECT signal_date AS date, breadth60, ret1_up_ratio AS up_ratio, up_ratio_ma10, "
        "hs300_close, hs300_ma250, hs300_vol20 FROM fact_macro_daily ORDER BY signal_date", conn)
    idx = pd.read_sql(
        "SELECT date, close, volume FROM index_daily WHERE code='000300' ORDER BY date", conn)
    shares = pd.read_sql(
        "SELECT date, shares_yi FROM etf_shares WHERE code='510300' ORDER BY date", conn)
    conn.close()

    df = st.merge(macro, on="date", how="left").merge(idx.rename(columns={"close": "hs"}), on="date", how="left")
    df["prev_state"] = df["state"].shift(1)
    n = len(df)
    # 特征
    df["b60_chg5"] = df["breadth60"].diff(5)
    df["dist_ma250"] = df["hs300_close"] / df["hs300_ma250"] - 1
    df["dist_low60"] = df["hs300_close"] / df["hs300_close"].rolling(60).min() - 1
    df["amt_ratio"] = idx["volume"] / idx["volume"].rolling(20).mean()
    sh = shares.set_index("date")["shares_yi"]
    df["shares_g20"] = df["date"].map(sh / sh.shift(20) - 1)
    # 市场级 dejavu（研究库日频中位的自身两年分位）
    try:
        rc = duckdb.connect(RESEARCH_DB, read_only=True)
        dj = rc.execute("""
            SELECT trade_date, med FROM (
              SELECT trade_date, median(ratio) AS med, COUNT(*) AS n FROM dejavu_full GROUP BY 1) WHERE n>=30
            ORDER BY trade_date""").df()
        rc.close()
        dj["trade_date"] = pd.to_datetime(dj["trade_date"]).dt.strftime("%Y-%m-%d")
        dj["dj_pct"] = dj["med"].rolling(500, min_periods=200).rank(pct=True)
        df = df.merge(dj[["trade_date", "dj_pct"]].rename(columns={"trade_date": "date"}), on="date", how="left")
    except Exception as e:  # noqa: BLE001
        print(f"dejavu 序列不可用，跳过该特征: {e}")
        df["dj_pct"] = np.nan

    # 事件与标签
    ev_idx = df.index[(df["state"] == "defense") & (df["up_ratio"] >= 0.70)].tolist()
    rows = []
    for i in ev_idx:
        fut = df.iloc[i + 1:i + 1 + HORIZON]
        att = fut.index[fut["state"] == "attack"]
        reversed_ = len(att) > 0
        lag = (att[0] - i) if reversed_ else None
        hs0 = df.at[i, "hs300_close"]
        fwd = {h: (df.at[min(i + h, n - 1), "hs300_close"] / hs0 - 1) if i + h < n else np.nan
               for h in (5, 10, 20)}
        r = df.loc[i]
        rows.append(dict(date=r["date"], rev=reversed_, lag=lag,
                         b60=r["breadth60"], b60_chg5=r["b60_chg5"], up=r["up_ratio"],
                         up10=r["up_ratio_ma10"], d250=r["dist_ma250"], dlow=r["dist_low60"],
                         amt=r["amt_ratio"], shg=r["shares_g20"], dj=r["dj_pct"],
                         **{f"fwd{h}": v for h, v in fwd.items()}))
    e = pd.DataFrame(rows)
    e["year"] = e["date"].str[:4]

    print(f"=== 被刺日频率：防御状态 + 普涨(≥70%) 共 {len(e)} 天（2015-2026）===")
    print(e.groupby("year").size().to_string())
    print(f"\n真反转占比（30日内引擎转攻）: {e['rev'].mean()*100:.1f}%  "
          f"（反转场景转攻滞后中位 {e.loc[e['rev'],'lag'].median():.0f} 个交易日）")

    print("\n=== P(真反转) 与 20日HS300前瞻 按特征分桶 ===")
    def bucket(col, cuts, labels):
        e[f"B_{col}"] = pd.cut(e[col], cuts, labels=labels)
        g = e.groupby(f"B_{col}", observed=True).agg(
            n=("rev", "size"), P反转=("rev", "mean"),
            fwd5=("fwd5", "mean"), fwd20=("fwd20", "mean"))
        g["P反转"] = (g["P反转"] * 100).round(0)
        g[["fwd5", "fwd20"]] = (g[["fwd5", "fwd20"]] * 100).round(2)
        print(f"\n[{col}]")
        print(g.to_string())

    bucket("b60", [0, .20, .30, 1], ["<20%", "20-30%", "≥30%"])
    bucket("up", [.70, .85, 1], ["70-85%", "≥85%"])
    bucket("up10", [0, .35, .45, 1], ["<35%", "35-45%", "≥45%"])
    bucket("amt", [0, 1.0, 1.5, 9], ["量平", "1-1.5x", ">1.5x"])
    if e["shg"].notna().sum() > 20:
        bucket("shg", [-9, 0, 0.10, 9], ["份额缩", "0~10%", ">10%"])
    if e["dj"].notna().sum() > 20:
        bucket("dj", [0, .33, .67, 1], ["异质(低)", "中", "羊群(高)"])

    print("\n=== 组合条件 ===")
    cond_a = (e["b60"] >= 0.30) & (e["up10"] >= 0.45)
    cond_b = (e["b60"] < 0.30) & (e["dj"] > 0.9)
    cond_c = (e["b60"] < 0.30) & (e["dj"] < 0.33)
    for name, c in [("广度≥30% 且 up10≥45%（引擎近转攻）", cond_a),
                    ("广度<30% 且 市场羊群高（dejavu>0.9）", cond_b),
                    ("广度<30% 且 市场异质（dejavu<0.33）", cond_c)]:
        seg = e[c]
        if len(seg):
            print(f"  {name}: n={len(seg)}  P反转={seg['rev'].mean()*100:.0f}%  "
                  f"fwd20={seg['fwd20'].mean()*100:+.2f}%")
    e.to_csv("/tmp/reversal_events.csv", index=False)
    print("\n明细已存 /tmp/reversal_events.csv")


if __name__ == "__main__":
    main()
