"""「滴水穿石」频谱因子评估（只读研究）：三个独立验证。

1. 进攻确认：叠加到触底切换回测交易（/tmp/bottom_switch_512480.csv）——
   用信号日前 5 日 band_ratio 中位数（严格 T-1 因果）分三档，看期望/胜率/击穿率是否单调改善；
2. 交叉验证：国家队份额吸筹时段（2023-12~2024-02、2024-07~09、2026-10~12，来自 etf_flow 独立发现）
   里 510300/510050 的频谱得分 vs 其他时段——两个独立数据源应互相印证"分批吸筹留脚印"；
3. 截面 IC：全股票型 ETF 池，因子(T-1 前 5 日中位) 对未来 5/20 日收益的逐日 Spearman IC，分年度。

运行：cd backend && .venv/bin/python scripts/research_spectral_eval.py
"""
from __future__ import annotations

import os

import duckdb
import numpy as np
import pandas as pd

RESEARCH_DB = os.path.abspath(os.environ.get("PENTAD_RESEARCH_DB", "../data/research_intraday.duckdb"))
MINUTES_DB = os.environ.get(
    "PENTAD_MINUTES_DB", "/Users/huangcheng/Desktop/workspace/pentad-minutes/etf_minute.duckdb")
TRADES = "/tmp/bottom_switch_512480.csv"

NATIONAL_WINDOWS = [
    ("2023-12-01", "2024-02-29"),
    ("2024-07-01", "2024-09-30"),
    ("2026-10-01", "2026-12-28"),
]


def causal_factor(c: duckdb.DuckDBPyConnection) -> None:
    """物化 T-1 前 5 日中位数因子（严格因果：只用信号日之前的数据）。"""
    c.execute("""
    CREATE OR REPLACE TEMP TABLE fac AS
    SELECT code, trade_date,
           median(band_ratio) OVER w5 AS f5
    FROM spectral_daily
    WINDOW w5 AS (PARTITION BY code ORDER BY trade_date
                  ROWS BETWEEN 5 PRECEDING AND 1 PRECEDING);
    CREATE OR REPLACE TEMP TABLE fac_lag AS
    SELECT code, trade_date,
           arg_max(f5, trade_date) OVER (PARTITION BY code ORDER BY trade_date
                                         ROWS BETWEEN 1 PRECEDING AND 1 PRECEDING) AS f_prev
    FROM fac;
    """)


def eval_offense(c: duckdb.DuckDBPyConnection) -> None:
    print("=" * 60)
    print("① 进攻确认：触底切换交易 × 频谱分档")
    t = pd.read_csv(TRADES)
    t["sig"] = pd.to_datetime(t["trade_date"]).dt.date
    # 取每笔信号日的前一交易日因子（bisect 对齐，严格 T-1）
    fac = c.execute("SELECT code, trade_date, f5 FROM fac WHERE f5 IS NOT NULL").df()
    fac["trade_date"] = pd.to_datetime(fac["trade_date"]).dt.date
    fac = fac[fac["code"] == "512480"].sort_values("trade_date")
    dates = fac["trade_date"].tolist()
    vals = fac["f5"].tolist()
    import bisect
    def prev_f5(sig):
        i = bisect.bisect_left(dates, sig)
        return vals[i - 1] if i > 0 else np.nan
    t["f_prev"] = t["sig"].map(prev_f5)
    t = t.dropna(subset=["f_prev"])
    t["tier"] = pd.qcut(t["f_prev"], 3, labels=["低", "中", "高"])
    g = t.groupby("tier", observed=True).agg(
        n=("ret", "size"), avg=("ret", "mean"), win=("ret", lambda x: (x > 0).mean()),
        broke=("broke", "mean"), factor=("f_prev", "mean")).round(4)
    print(g.to_string())
    print(f"\n全样本: n={len(t)} avg={t['ret'].mean()*100:+.2f}% win={(t['ret']>0).mean()*100:.0f}%")


def eval_national(c: duckdb.DuckDBPyConnection) -> None:
    print("=" * 60)
    print("② 交叉验证：国家队吸筹时段 vs 其他时段（510300/510050 日频 band_ratio）")
    df = c.execute("""
        SELECT code, trade_date, band_ratio FROM spectral_daily
        WHERE code IN ('510300','510050')""").df()
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    for code, g in df.groupby("code"):
        in_w = pd.Series(False, index=g.index)
        for s, e in NATIONAL_WINDOWS:
            in_w |= (g["trade_date"] >= s) & (g["trade_date"] <= e)
        acc = g.loc[in_w, "band_ratio"].mean()
        rest = g.loc[~in_w, "band_ratio"].mean()
        print(f"  {code}: 吸筹时段均值 {acc:.4f} (n={in_w.sum()})  "
              f"其他时段 {rest:.4f} (n={(~in_w).sum()})  提升 {(acc / rest - 1) * 100:+.1f}%")


def eval_ic(c: duckdb.DuckDBPyConnection) -> None:
    print("=" * 60)
    print("③ 截面 IC：因子(T-1前5日中位) vs 未来5/20日收益")
    mc = duckdb.connect(MINUTES_DB, read_only=True)
    px = mc.execute("""
        SELECT code, trade_date, arg_max(close::DOUBLE, bar_time) AS close
        FROM minute_bars GROUP BY 1,2""").df()
    mc.close()
    px["trade_date"] = pd.to_datetime(px["trade_date"]).dt.date
    piv = px.pivot(index="trade_date", columns="code", values="close").sort_index()
    for h in (5, 20):
        fwd = piv.shift(-h) / piv - 1
        fac = c.execute("SELECT code, trade_date, f5 FROM fac WHERE f5 IS NOT NULL").df()
        fac["trade_date"] = pd.to_datetime(fac["trade_date"]).dt.date
        fm = fac.pivot(index="trade_date", columns="code", values="f5").reindex(piv.index)
        ics = []
        years = []
        rows = fm.index
        for i in range(len(rows) - h):
            a, b = fm.iloc[i], fwd.iloc[i]
            m = a.notna() & b.notna()
            if m.sum() >= 30:
                r = np.corrcoef(a[m].rank(), b[m].rank())[0, 1]
                if np.isfinite(r):
                    ics.append(r)
                    years.append(rows[i].year)
        s = pd.Series(ics, index=pd.Index(years, name="year"))
        yearly = s.groupby(level=0).agg(["size", "mean"]).round(4)
        print(f"\n  持有 {h} 日: 全期日均IC={s.mean():+.4f}  ICIR={s.mean()/s.std():.2f}  "
              f"正IC占比={(s>0).mean()*100:.0f}%  样本天数={len(s)}")
        print("  分年IC:")
        print(yearly.to_string())


if __name__ == "__main__":
    c = duckdb.connect(RESEARCH_DB, read_only=True)
    causal_factor(c)
    eval_offense(c)
    eval_national(c)
    eval_ic(c)
