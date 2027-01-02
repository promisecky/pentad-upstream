# -*- coding: utf-8 -*-
"""HPI（羊群-位置交互因子）验证（只读研究，clean-room 冻结口径）。

冻结定义：
- 羊群度 herd = 该腿/票 dejavu pct_2y（>0.9 记羊群日）；
- 位置 pos = 收盘在 120 日 [min,max] 区间的分位（0 底 1 顶）；
- S1 风格反杀：腿 X 高位羊群（herd>0.9 & pos>0.8）→ 未来10日 X 跑输另一腿；
- S2 底部耗尽：指数高位...低位羊群（herd>0.9 & pos<0.2）→ 未来20日市场正收益；
- 腿：防御=510880，进攻=159915（2009/2011 起）；策略腿=ranking TOP20 等权（2015 起）。
检验：事件研究（重叠期保守 t = mean/se/√h）、27 格参数邻域符号一致性、
单票截面复制（高位羊群 vs 高位异质的前瞻相对收益）、IS(≤2019)/OOS(≥2020) 分段。

运行：cd backend && .venv/bin/python scripts/research_hpi.py
"""
from __future__ import annotations

import os
import sqlite3

import pandas as pd
import numpy as np

PENTAD_DB = os.environ.get("PENTAD_DB", "../data/dailyscope.db")


def load():
    conn = sqlite3.connect(f"file:{PENTAD_DB}?mode=ro", uri=True)
    dj = pd.read_sql("SELECT code, date, pct_2y FROM etf_dejavu WHERE pct_2y IS NOT NULL", conn)
    px = pd.read_sql("SELECT code, date, close FROM etf_daily", conn)
    conn.close()
    dj["date"] = pd.to_datetime(dj["date"])
    px["date"] = pd.to_datetime(px["date"])
    return dj, px


def panel(px, dj, code):
    s = px[px["code"] == code].set_index("date")["close"].sort_index()
    d = dj[dj["code"] == code].set_index("date")["pct_2y"]
    out = pd.DataFrame({"px": s}).join(d, how="left")
    lo = out["px"].rolling(120).min()
    hi = out["px"].rolling(120).max()
    out["pos"] = (out["px"] - lo) / (hi - lo)
    out["ret"] = out["px"].pct_change(fill_method=None)
    return out


def nw_t(series, h):
    """重叠前瞻窗口的保守 t：均值/标准误/√h。"""
    if len(series) < 8:
        return np.nan
    return series.mean() / (series.std() / np.sqrt(len(series))) / np.sqrt(h)


def leg_events(defp, offp, herd_th, pos_hi, pos_lo, horizon, start=None):
    rows = []
    for name, leg, other in (("防御", defp, offp), ("进攻", offp, defp)):
        j = pd.DataFrame({"herd": leg["pct_2y"], "pos": leg["pos"]}).join(
            pd.DataFrame({"r_self": leg["ret"], "r_other": other["ret"]}), how="left")
        j = j.dropna(subset=["herd", "pos"])
        if start:
            j = j[j.index >= start]
        idx = j.index
        for i in range(len(j) - horizon):
            r = j.iloc[i]
            if not (r["herd"] > herd_th):
                continue
            seg = j.iloc[i + 1:i + 1 + horizon]
            spread_self = ((1 + seg["r_self"]).prod() - (1 + seg["r_other"]).prod()) * 100
            if r["pos"] > pos_hi:
                rows.append(("S1", name, idx[i], spread_self))
            elif r["pos"] < pos_lo:
                mkt = ((1 + seg["r_self"]).prod() - 1) * 100
                rows.append(("S2low", name, idx[i], mkt))
    return pd.DataFrame(rows, columns=["sig", "leg", "date", "value"])


def main() -> None:
    dj, px = load()
    defp = panel(px, dj, "510880")
    offp = panel(px, dj, "159915")
    idx = panel(px, dj, "510300")

    print("=" * 70)
    print("【1】冻结口径事件研究（阈值0.9 / 位置窗120 / S1持有10日 / S2持有20日）")
    s1 = leg_events(defp, offp, 0.9, 0.8, 0.2, 10)
    for (sig, leg), g in s1.groupby(["sig", "leg"]):
        v = g["value"]
        tag = "腿间差(该腿-对腿)" if sig == "S1" else "该腿20日绝对收益"
        print(f"  {sig} {leg}腿: n={len(v)}  {tag}均值 {v.mean():+.2f}  中位 {v.median():+.2f}  "
              f"t={nw_t(v, 10 if sig=='S1' else 20):+.2f}")
    # S2 用指数腿（市场级）
    j2 = idx.dropna(subset=["pct_2y", "pos"])
    vals = []
    for i in range(len(j2) - 20):
        r = j2.iloc[i]
        if r["pct_2y"] > 0.9 and r["pos"] < 0.2:
            vals.append(((1 + j2["ret"].iloc[i + 1:i + 21]).prod() - 1) * 100)
    v = pd.Series(vals)
    print(f"  S2 指数低位羊群: n={len(v)}  20日市场收益均值 {v.mean():+.2f}%  胜率 {(v>0).mean()*100:.0f}%  "
          f"t={nw_t(v,20):+.2f}  （预期为正=耗尽见底）")

    print("\n【2】IS/OOS 分段（S1 两腿合并，|方向|需两段一致）")
    for seg_name, st, en in (("IS 2009-2019", None, "2020-01-01"), ("OOS 2020-2026", "2020-01-01", None)):
        g = s1[s1["sig"] == "S1"]
        if st:
            g = g[g["date"] >= pd.Timestamp(st)]
        if en:
            g = g[g["date"] < pd.Timestamp(en)]
        for leg, gg in g.groupby("leg"):
            print(f"  {seg_name} {leg}: n={len(gg)}  均值 {gg['value'].mean():+.2f}pp")

    print("\n【3】参数邻域 27 格（S1，两腿合并均值符号；期望为负）")
    consistency = 0
    total = 0
    for w in (60, 120, 250):
        for th in (0.85, 0.9, 0.95):
            for h in (5, 10, 20):
                defp_w = defp.copy()
                offp_w = offp.copy()
                for p in (defp_w, offp_w):
                    lo = p["px"].rolling(w).min()
                    hi = p["px"].rolling(w).max()
                    p["pos"] = (p["px"] - lo) / (hi - lo)
                r = leg_events(defp_w, offp_w, th, 0.8, 0.2, h)
                m = r["value"].mean()
                total += 1
                consistency += int(m < 0)
                if w == 120:
                    print(f"  窗{w} 阈{th} 持{h}: 均值 {m:+.2f}pp  n={len(r)}")
    print(f"  → 27格中 S1 符号正确（负）: {consistency}/{total}")

    print("\n【4】单票截面复制（2019+，前向10日相对同类中位收益）")
    cat = sqlite3.connect(f"file:{PENTAD_DB}?mode=ro", uri=True)
    cmap = dict(cat.execute("SELECT code, category FROM etf_category").fetchall())
    cat.close()
    pxp = px.pivot(index="date", columns="code", values="close").sort_index()
    rets = pxp.pct_change(fill_method=None)
    fwd10 = (1 + rets).rolling(10).apply(lambda x: x.prod(), raw=True).shift(-10)
    djw = dj.pivot(index="date", columns="code", values="pct_2y")
    posw = ((pxp - pxp.rolling(120).min()) / (pxp.rolling(120).max() - pxp.rolling(120).min()))
    rows = []
    d0 = pd.Timestamp("2019-01-01")
    for d in pxp.index[pxp.index >= d0]:
        if d not in djw.index or d not in posw.index:
            continue
        h = djw.loc[d]
        p = posw.loc[d]
        f = fwd10.loc[d] if d in fwd10.index else None
        if f is None:
            continue
        m = h.notna() & p.notna() & f.notna()
        if m.sum() < 30:
            continue
        rel = (f[m] * 100) - (f[m].median())
        hh = h[m] > 0.9
        hi_pos = p[m] > 0.8
        lo_pos = p[m] < 0.2
        rows.append(dict(date=d,
                         hi_herd=rel[hh & hi_pos].mean(), hi_plain=rel[(~hh) & hi_pos].mean(),
                         n_hi_herd=int((hh & hi_pos).sum()),
                         lo_herd=rel[hh & lo_pos].mean(), lo_plain=rel[(~hh) & lo_pos].mean(),
                         n_lo_herd=int((hh & lo_pos).sum())))
    daily = pd.DataFrame(rows).dropna(subset=["hi_herd", "hi_plain"])
    spread_hi = daily["hi_herd"] - daily["hi_plain"]
    d2 = pd.DataFrame(rows).dropna(subset=["lo_herd", "lo_plain"])
    spread_lo = d2["lo_herd"] - d2["lo_plain"]
    print(f"  高位: 羊群票-异质票 10日相对收益 日均 {spread_hi.mean():+.3f}pp  "
          f"日均羊群样本数 {daily['n_hi_herd'].mean():.0f}  t={spread_hi.mean()/(spread_hi.std()/np.sqrt(len(spread_hi))):+.2f}")
    print(f"  低位: 羊群票-异质票 10日相对收益 日均 {spread_lo.mean():+.3f}pp  "
          f"日均羊群样本数 {d2['n_lo_herd'].mean():.0f}  t={spread_lo.mean()/(spread_lo.std()/np.sqrt(len(spread_lo))):+.2f}")


if __name__ == "__main__":
    main()
