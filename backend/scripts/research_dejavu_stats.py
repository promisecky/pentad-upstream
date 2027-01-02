"""dejavu 全市场统计检验（只读研究）。

1. 全市场触底切换：每只权益 ETF 触碰**自己**的 60 日前底（±1%）+ 当日广度较 09:35 回升 ≥2pp
   + 危险区日 → 10:00 后首个满足分钟入场；TP+2.5%/SL-0.4%/5 日时间止损（与用户 12 月纪律同参）。
   样本从 75 笔扩到数万笔，检验 dejavu(T-1 f5) 对**击穿率/期望**的分层效力；
2. 截面 IC：dejavu f5 vs 未来 5/20 日收益，逐日 Spearman，分年度；
3. dejavu × 频谱 band_ratio 全池相关性。

运行：cd backend && .venv/bin/python scripts/research_dejavu_stats.py
"""
from __future__ import annotations

import os
import sqlite3

import duckdb
import numpy as np
import pandas as pd

RESEARCH_DB = os.path.abspath(os.environ.get("PENTAD_RESEARCH_DB", "../data/research_intraday.duckdb"))
MINUTES_DB = os.environ.get(
    "PENTAD_MINUTES_DB", "/Users/huangcheng/Desktop/workspace/pentad-minutes/etf_minute.duckdb")
PENTAD_DB = os.path.abspath(os.environ.get("PENTAD_DB", "../data/dailyscope.db"))
TP, SL, HOLD = 0.025, -0.004, 5


def main() -> None:
    c = duckdb.connect()
    c.execute(f"ATTACH '{RESEARCH_DB}' AS r (READ_ONLY)")
    c.execute(f"ATTACH '{MINUTES_DB}' AS m (READ_ONLY)")
    db = sqlite3.connect(f"file:{PENTAD_DB}?mode=ro", uri=True)
    cat = pd.read_sql("SELECT code, category FROM etf_category", db)
    db.close()
    c.register("catdf", cat)
    c.execute("CREATE TEMP TABLE cat AS SELECT code, category FROM catdf")

    # 危险区日（510300 + 分钟广度）与全局交易日序号
    c.execute("""
    CREATE TEMP TABLE hs_d AS
        SELECT trade_date, arg_max(close::DOUBLE, bar_time) AS close FROM m.minute_bars
        WHERE code='510300' GROUP BY 1;
    CREATE TEMP TABLE gdays AS
        SELECT trade_date, row_number() OVER (ORDER BY trade_date) AS di FROM hs_d ORDER BY di;
    CREATE TEMP TABLE bd AS
        SELECT trade_date,
               arg_max(breadth60, bar_time) FILTER (WHERE strftime(bar_time,'%H:%M')='15:00') AS b_close,
               arg_max(breadth60, bar_time) FILTER (WHERE strftime(bar_time,'%H:%M')='09:35') AS b_start
        FROM r.breadth_minute GROUP BY 1;
    CREATE TEMP TABLE hs_ma AS
        SELECT trade_date, close,
               avg(close) OVER (ORDER BY trade_date
                                ROWS BETWEEN 250 PRECEDING AND 1 PRECEDING) AS ma250
        FROM hs_d;
    CREATE TEMP TABLE danger AS
        SELECT h.trade_date, g.di, b.b_start
        FROM hs_ma h JOIN gdays g USING (trade_date) JOIN bd b USING (trade_date)
        WHERE h.close < h.ma250 AND b.b_close < 0.30 AND b.b_start IS NOT NULL;
    -- 每票日线与前底
    CREATE TEMP TABLE dc AS
        SELECT code, trade_date, arg_max(close::DOUBLE, bar_time) AS close
        FROM m.minute_bars GROUP BY 1,2;
    CREATE TEMP TABLE dlo AS
        SELECT code, trade_date, close,
               min(close) OVER (PARTITION BY code ORDER BY trade_date
                                ROWS BETWEEN 60 PRECEDING AND 1 PRECEDING) AS prior_low
        FROM dc;
    """)

    # 入场：触自己的前底 + 广度回升
    c.execute(f"""
    CREATE TEMP TABLE entry AS
        SELECT t.code, t.trade_date AS sig, e.di, d.prior_low,
               min(t.bar_time) AS entry_ts, arg_min(t.close::DOUBLE, t.bar_time) AS entry_px
        FROM m.minute_bars t
        JOIN r.dejavu_full u ON u.code = t.code
        JOIN dlo d ON d.code = t.code AND d.trade_date = t.trade_date
        JOIN danger e ON e.trade_date = t.trade_date
        JOIN r.breadth_minute b ON b.trade_date = t.trade_date AND b.bar_time = t.bar_time
        WHERE strftime(t.bar_time,'%H:%M') >= '10:00'
          AND d.prior_low IS NOT NULL
          AND t.close::DOUBLE <= d.prior_low * 1.01
          AND b.breadth60 >= e.b_start + 0.02
        GROUP BY 1,2,3,4;
    CREATE TEMP TABLE path AS
        SELECT e.code, e.sig, e.di, e.entry_ts, e.entry_px, t.bar_time,
               (t.close::DOUBLE / e.entry_px - 1) AS r
        FROM entry e
        JOIN m.minute_bars t ON t.code = e.code
        JOIN gdays g ON g.trade_date = t.trade_date AND g.di BETWEEN e.di AND e.di + {HOLD}
        WHERE t.bar_time > e.entry_ts;
    CREATE TEMP TABLE exits AS
        WITH tp AS (SELECT code, sig, min(bar_time) ts FROM path WHERE r >= {TP} GROUP BY 1,2),
             sl AS (SELECT code, sig, min(bar_time) ts FROM path WHERE r <= {SL} GROUP BY 1,2),
             te AS (SELECT code, sig, max(bar_time) ts FROM path GROUP BY 1,2)
        SELECT p.code, p.sig, p.di, p.entry_ts, p.entry_px,
               CASE WHEN tp.ts IS NOT NULL AND (sl.ts IS NULL OR tp.ts<=sl.ts) THEN 'tp'
                    WHEN sl.ts IS NOT NULL THEN 'sl' ELSE 'time' END AS rule,
               COALESCE(tp.ts, sl.ts, te.ts) AS exit_ts
        FROM (SELECT DISTINCT code, sig, di, entry_ts, entry_px FROM path) p
        LEFT JOIN tp USING (code, sig) LEFT JOIN sl USING (code, sig) LEFT JOIN te USING (code, sig);
    """)

    trades = c.execute(f"""
    SELECT x.code, x.sig AS trade_date, x.rule,
           x.entry_px, t2.close::DOUBLE / x.entry_px - 1 AS ret,
           br.broke, f.f5
    FROM exits x
    JOIN m.minute_bars t2 ON t2.code = x.code AND t2.bar_time = x.exit_ts
    LEFT JOIN (SELECT e.code, e.sig, bool_or(dd.close < e.prior_low*0.98) AS broke
               FROM entry e JOIN dc dd ON dd.code = e.code
               JOIN gdays g ON g.trade_date = dd.trade_date AND g.di BETWEEN e.di+1 AND e.di+{HOLD}
               GROUP BY 1,2) br ON br.code = x.code AND br.sig = x.sig
    LEFT JOIN r.dejavu_full f ON f.code = x.code AND f.trade_date = x.sig;
    """).df()
    trades["f5"] = trades["f5"].fillna(trades.groupby("code")["f5"].transform("median"))
    print(f"全市场触底切换样本: {len(trades):,} 笔 / {trades['code'].nunique()} 只")

    print("\n① 按 dejavu(T-1 f5) 全池三分位:")
    trades["tier"] = pd.qcut(trades["f5"], 3, labels=["低", "中", "高"])
    print(trades.groupby("tier", observed=True).agg(
        n=("ret", "size"), avg=("ret", "mean"), win=("ret", lambda x: (x > 0).mean()),
        broke=("broke", "mean"), f5=("f5", "mean")).round(4).to_string())

    print("\n② 分年度击穿率（低档 vs 高档）:")
    trades["year"] = pd.to_datetime(trades["trade_date"]).dt.year
    piv = trades.pivot_table(index="year", columns="tier", values="broke",
                             aggfunc="mean", observed=True)
    cnt = trades.pivot_table(index="year", columns="tier", values="ret",
                             aggfunc="size", observed=True)
    print(pd.concat([piv.round(3), cnt.rename(columns={t: f"n_{t}" for t in cnt.columns})],
                    axis=1).to_string())

    print("\n③ 按分类（宽基/行业/风格）分档击穿率:")
    trades = trades.merge(cat.assign(code=cat["code"]), on="code", how="left")
    g = trades.dropna(subset=["category"]).groupby(["category", "tier"], observed=True).agg(
        n=("ret", "size"), avg=("ret", "mean"), broke=("broke", "mean")).round(4)
    print(g.to_string())

    print("\n④ 截面 IC（dejavu f5 vs 未来5/20日收益，全池逐日Spearman）:")
    px = c.execute("""
        SELECT code, trade_date, arg_max(close::DOUBLE, bar_time) AS close
        FROM m.minute_bars GROUP BY 1,2""").df()
    piv_px = px.pivot(index="trade_date", columns="code", values="close").sort_index()
    fac = c.execute("SELECT code, trade_date, f5 FROM r.dejavu_full WHERE f5 IS NOT NULL").df()
    fac["trade_date"] = pd.to_datetime(fac["trade_date"])
    fm = fac.pivot(index="trade_date", columns="code", values="f5").reindex(piv_px.index)
    for h in (5, 20):
        fwd = piv_px.shift(-h) / piv_px - 1
        ics, years = [], []
        idx = fm.index
        a_rank = fm.rank(axis=1)
        b_rank = fwd.rank(axis=1)
        for i in range(len(idx) - h):
            a, b = a_rank.iloc[i], b_rank.iloc[i]
            m = a.notna() & b.notna()
            if m.sum() >= 30:
                r = np.corrcoef(a[m], b[m])[0, 1]
                if np.isfinite(r):
                    ics.append(r)
                    years.append(idx[i].year)
        s = pd.Series(ics, index=pd.Index(years))
        print(f"  持有{h}日: 全期IC={s.mean():+.4f} ICIR={s.mean()/s.std():.2f} "
              f"正IC占比={(s>0).mean()*100:.0f}% 天数={len(s)}")
        print(s.groupby(level=0).mean().round(4).to_string())

    print("\n⑤ dejavu × 频谱 相关性（全池 code-day）:")
    j = c.execute("""
        SELECT f.code, f.trade_date, f.ratio AS dj, s.band_ratio AS sp
        FROM r.dejavu_full f JOIN r.spectral_daily s
          ON s.code=f.code AND s.trade_date=f.trade_date""").df()
    print(f"  n={len(j):,}  Pearson={j['dj'].corr(j['sp']):.3f}  "
          f"Spearman={j['dj'].rank().corr(j['sp'].rank()):.3f}")


if __name__ == "__main__":
    main()
