"""HPI 共识探测器的策略级 Overlay 回测（只读研究）。

在全天气真实日度贡献数据（allweather_pnl_daily）上叠加两个冻结规则，比较
净值/Sharpe/Calmar/MDD/分年：

- Overlay A（派发共识减仓）：进攻代理腿(159915) 高位共识(pct>0.9 & pos120>0.8)
  触发后 10 个交易日，进攻袖贡献 ×0.5（另一半视同现金，贡献归零）；
- Overlay B（耗尽共识试探）：指数(510300) 低位共识(pct>0.9 & pos120<0.2)
  触发后 10 个交易日，若当日 state=defense，组合 += 0.25 × 当日进攻排名TOP20等权收益
  （反事实进攻袖，来自 ranking_daily + etf_daily）。

信号定义与 research_hpi.py 冻结口径一致（代理腿/指数腿，阈值 0.9，位置窗 120）。
运行：cd backend && .venv/bin/python scripts/research_hpi_overlay.py
"""
from __future__ import annotations

import os
import sqlite3

import numpy as np
import pandas as pd

PENTAD_DB = os.environ.get("PENTAD_DB", "../data/dailyscope.db")
HOLD = 10
SCALE_A = 0.5
PROBE_B = 0.25


def load() -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    conn = sqlite3.connect(f"file:{PENTAD_DB}?mode=ro", uri=True)
    pnl = pd.read_sql(
        "SELECT date, sleeve, contribution FROM allweather_pnl_daily", conn)
    st = pd.read_sql("SELECT date, state FROM allweather_state_daily", conn)
    rk = pd.read_sql(
        "SELECT signal_date AS date, code FROM ranking_daily "
        "WHERE strategy='attack' AND rank<=20 AND code IS NOT NULL", conn)
    px = pd.read_sql("SELECT code, date, close FROM etf_daily", conn)
    dj = pd.read_sql("SELECT code, date, pct_2y FROM etf_dejavu WHERE pct_2y IS NOT NULL", conn)
    conn.close()
    return pnl, st.merge(rk, on="date", how="left"), dict(px=px, dj=dj, st=st)


def leg_series(px: pd.DataFrame, dj: pd.DataFrame, code: str) -> pd.DataFrame:
    s = px[px.code == code].set_index("date")["close"].sort_index()
    d = dj[dj.code == code].set_index("date")["pct_2y"]
    out = pd.DataFrame({"px": s}).join(d, how="left")
    lo = out["px"].rolling(120).min()
    hi = out["px"].rolling(120).max()
    out["pos"] = (out["px"] - lo) / (hi - lo)
    out["ret"] = out["px"].pct_change(fill_method=None)
    return out


def metrics(nav: pd.Series, label: str) -> dict:
    r = nav.pct_change(fill_method=None).dropna()
    ann = r.mean() * 244
    vol = r.std() * np.sqrt(244)
    dd = (nav / nav.cummax() - 1).min()
    return dict(策略=label, 年化=f"{ann*100:.1f}%", 波动=f"{vol*100:.1f}%",
                Sharpe=f"{ann/vol:.2f}", MDD=f"{dd*100:.1f}%",
                Calmar=f"{ann/abs(dd):.2f}")


def main() -> None:
    pnl, rk, extra = load()
    px, dj, st = extra["px"], extra["dj"], extra["st"]
    daily = pnl.groupby("date").agg(port=("contribution", "sum"),
                                     atk=("contribution", lambda s: 0.0))
    atk = pnl[pnl.sleeve == "attack"].groupby("date")["contribution"].sum()
    daily["atk"] = atk
    daily = daily.join(st.set_index("date")["state"], how="left").sort_index()
    daily.index = pd.to_datetime(daily.index)

    # 进攻排名 TOP20 等权日收益（Overlay B 反事实袖）
    rets = px.pivot(index="date", columns="code", values="close").pct_change(fill_method=None)
    rets.index = pd.to_datetime(rets.index)
    rk["date"] = pd.to_datetime(rk["date"])
    atk_cf = []
    for d, g in rk.groupby("date"):
        codes = [c for c in g["code"].tolist() if c in rets.columns]
        row = rets.loc[d, codes] if (d in rets.index and codes) else None
        if row is not None:
            atk_cf.append((d, row.mean()))
    atk_cf = pd.Series(dict(atk_cf)).sort_index()

    off = leg_series(px, dj, "159915")
    idx = leg_series(px, dj, "510300")
    off.index = pd.to_datetime(off.index)
    idx.index = pd.to_datetime(idx.index)
    s1_days = off.index[(off["pct_2y"] > 0.9) & (off["pos"] > 0.8)]
    s2_days = idx.index[(idx["pct_2y"] > 0.9) & (idx["pos"] < 0.2)]
    print(f"S1 触发 {len(s1_days)} 次，S2 触发 {len(s2_days)} 次（2015-2026）")

    dates = daily.index
    mask_a = pd.Series(False, index=dates)
    for d in s1_days:
        i = dates.get_indexer([d])[0]
        if i >= 0:
            mask_a.iloc[i + 1:i + 1 + HOLD] = True
    mask_b = pd.Series(False, index=dates)
    for d in s2_days:
        i = dates.get_indexer([d])[0]
        if i >= 0:
            mask_b.iloc[i + 1:i + 1 + HOLD] = True

    base = daily["port"]
    ov_a = base - daily["atk"] * mask_a * (1 - SCALE_A)
    ov_b = base + pd.Series([PROBE_B * atk_cf.get(d, 0.0) if m and daily.at[d, "state"] == "defense"
                             else 0.0 for m, d in zip(mask_b, dates)], index=dates)
    ov_ab = ov_a + (ov_b - base)

    rows = []
    for label, r in (("基线全天候", base), ("+Overlay A(派发减仓)", ov_a),
                     ("+Overlay B(耗尽试探)", ov_b), ("+A+B", ov_ab)):
        nav = (1 + r.fillna(0)).cumprod()
        rows.append(metrics(nav, label))
    print(pd.DataFrame(rows).to_string(index=False))

    print("\n分年（年化收益%）:")
    yr = pd.DataFrame({
        "基线": base.groupby(base.index.year).apply(lambda s: ((1 + s.fillna(0)).prod() - 1) * 100),
        "A": ov_a.groupby(ov_a.index.year).apply(lambda s: ((1 + s.fillna(0)).prod() - 1) * 100),
        "B": ov_b.groupby(ov_b.index.year).apply(lambda s: ((1 + s.fillna(0)).prod() - 1) * 100),
        "AB": ov_ab.groupby(ov_ab.index.year).apply(lambda s: ((1 + s.fillna(0)).prod() - 1) * 100),
    }).round(2)
    print(yr.to_string())
    print(f"\nOverlay 生效天数: A={mask_a.sum()} B={mask_b.sum()} / 总 {len(dates)}")


if __name__ == "__main__":
    main()
