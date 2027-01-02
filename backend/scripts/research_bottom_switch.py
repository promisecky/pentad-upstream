"""触底切换规则回测（只读研究，DuckDB 集合化）：把 2026-12 手动盘中切换的"盘感"冻结成规则验证。

规则（冻结参数，源自用户 12 月成交记录与自述）：
- 危险区日：510300 收盘 < MA250 且 当日收盘 breadth60 < 30%（全部由分钟档案自建，不依赖主库日线）；
- 入场触发：危险区内，510300 某分钟收盘 ≤ 前底(过去60个交易日收盘最低价，不含当日)×1.01，
  且分时 breadth60 较当日 09:35 回升 ≥2pp，取 10:00 后首个满足分钟入场；
- 出场：目标标的分钟路径 TP +2.5% / SL -0.4%（按分钟先后取先触发者）/ 5 个交易日末收盘时间止损；
- 对照：同信号日 15:00 收盘入场、持有 5 日（剥离"分钟级择时"贡献）；
- 击穿统计：信号后 5 日内收盘跌破前底 -2% 的比例（左侧接刀的真实代价）。

数据：research_intraday.duckdb(breadth_minute) + pentad-minutes 分钟档案。
运行：cd backend && .venv/bin/python scripts/research_bottom_switch.py [--target 512480]
"""
from __future__ import annotations

import argparse
import os

import duckdb
import pandas as pd

RESEARCH_DB = os.path.abspath(os.environ.get("PENTAD_RESEARCH_DB", "../data/research_intraday.duckdb"))
MINUTES_DB = os.path.abspath(os.environ.get(
    "PENTAD_MINUTES_DB", "/Users/huangcheng/Desktop/workspace/pentad-minutes/etf_minute.duckdb"))

TP, SL, HOLD_DAYS = 0.025, -0.004, 5
NEAR_LOW, BREADTH_RISE = 1.01, 0.02


def main() -> None:
    global TP, SL
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="510300", help="入场标的（宽基或行业ETF）")
    ap.add_argument("--tp", type=float, default=TP)
    ap.add_argument("--sl", type=float, default=SL)
    args = ap.parse_args()
    TP, SL = args.tp, args.sl

    c = duckdb.connect()
    c.execute(f"ATTACH '{RESEARCH_DB}' AS r (READ_ONLY)")
    c.execute(f"ATTACH '{MINUTES_DB}' AS m (READ_ONLY)")

    # 分钟序列与日线派生
    c.execute(f"""
    CREATE TEMP TABLE hs AS
        SELECT trade_date, bar_time, close::DOUBLE AS cl
        FROM m.minute_bars WHERE code='510300';
    CREATE TEMP TABLE tg AS
        SELECT trade_date, bar_time, close::DOUBLE AS cl
        FROM m.minute_bars WHERE code='{args.target}';
    CREATE TEMP TABLE daily AS
        SELECT trade_date, arg_max(cl, bar_time) AS close FROM hs GROUP BY 1;
    CREATE TEMP TABLE dinfo AS
        SELECT *,
               avg(close) OVER w250 AS ma250,
               min(close) OVER w60  AS prior_low,
               row_number() OVER (ORDER BY trade_date) AS di
        FROM daily
        WINDOW w250 AS (ORDER BY trade_date ROWS BETWEEN 250 PRECEDING AND 1 PRECEDING),
               w60  AS (ORDER BY trade_date ROWS BETWEEN 60 PRECEDING AND 1 PRECEDING);
    CREATE TEMP TABLE bd AS
        SELECT trade_date,
               arg_max(breadth60, bar_time) FILTER (
                   WHERE strftime(bar_time,'%H:%M')='15:00') AS b_close,
               arg_max(breadth60, bar_time) FILTER (
                   WHERE strftime(bar_time,'%H:%M')='09:35') AS b_start
        FROM r.breadth_minute GROUP BY 1;
    CREATE TEMP TABLE danger AS
        SELECT d.trade_date, d.di, d.prior_low, b.b_start
        FROM dinfo d JOIN bd b USING (trade_date)
        WHERE d.close < d.ma250 AND b.b_close < 0.30
          AND d.prior_low IS NOT NULL AND b.b_start IS NOT NULL;
    """)

    # 入场分钟：触底 + 广度回升双条件，取 10:00 后首个
    c.execute(f"""
    CREATE TEMP TABLE entry AS
        SELECT g.trade_date AS sig, g.di, g.prior_low,
               min(h.bar_time) AS entry_ts, arg_min(h.cl, h.bar_time) AS entry_px
        FROM danger g
        JOIN hs h ON h.trade_date = g.trade_date
        JOIN r.breadth_minute b
             ON b.trade_date = h.trade_date AND b.bar_time = h.bar_time
        WHERE strftime(h.bar_time,'%H:%M') >= '10:00'
          AND h.cl <= g.prior_low * {NEAR_LOW}
          AND b.breadth60 >= g.b_start + {BREADTH_RISE}
        GROUP BY 1, 2, 3;
    """)

    # 成交价换算到目标标的：入场分钟当日目标标的的当根或之后第一根分钟线
    c.execute("""
    CREATE TEMP TABLE entry2 AS
        SELECT e.sig, e.di, e.prior_low,
               min(t.bar_time) AS entry_ts, arg_min(t.cl, t.bar_time) AS entry_px
        FROM entry e
        JOIN tg t ON t.trade_date = e.sig AND t.bar_time >= e.entry_ts
        GROUP BY 1, 2, 3;
    """)
    c.execute("CREATE OR REPLACE TEMP TABLE entry AS SELECT * FROM entry2")

    # 出场比赛道：入场分钟之后、5 个交易日之内的目标标的分钟路径
    c.execute(f"""
    CREATE TEMP TABLE tpath AS
        SELECT e.sig, e.entry_px, t.bar_time, t.cl,
               (t.cl / e.entry_px - 1) AS r
        FROM entry e
        JOIN tg t ON t.trade_date = (SELECT trade_date FROM dinfo WHERE di = e.di)
                  OR t.trade_date IN (SELECT trade_date FROM dinfo
                                      WHERE di > e.di AND di <= e.di + {HOLD_DAYS})
        JOIN dinfo dd ON dd.trade_date = t.trade_date
        WHERE t.bar_time > e.entry_ts AND dd.di <= e.di + {HOLD_DAYS};
    CREATE TEMP TABLE exits AS
        WITH tp AS (SELECT sig, min(bar_time) AS ts FROM tpath WHERE r >= {TP} GROUP BY 1),
             sl AS (SELECT sig, min(bar_time) AS ts FROM tpath WHERE r <= {SL} GROUP BY 1),
             te AS (SELECT sig, max(bar_time) AS ts FROM tpath GROUP BY 1)
        SELECT e.sig, e.di, e.entry_ts, e.entry_px,
               CASE WHEN tp.ts IS NOT NULL AND (sl.ts IS NULL OR tp.ts <= sl.ts) THEN 'tp'
                    WHEN sl.ts IS NOT NULL THEN 'sl' ELSE 'time' END AS rule,
               COALESCE(tp.ts, sl.ts, te.ts) AS exit_ts
        FROM entry e
        LEFT JOIN tp ON tp.sig = e.sig
        LEFT JOIN sl ON sl.sig = e.sig
        LEFT JOIN te ON te.sig = e.sig;
    """)

    # 汇总：盈亏 / 对照 / 击穿
    trades = c.execute(f"""
    SELECT x.sig AS trade_date, x.entry_ts, x.entry_px, x.rule,
           t.cl AS exit_px, (t.cl / x.entry_px - 1) AS ret,
           br.broke,
           (SELECT arg_max(cl, bar_time) FROM tg
             WHERE tg.trade_date = x.sig) AS sig_close,
           (SELECT arg_max(cl, bar_time) FROM tg
             WHERE tg.trade_date = (SELECT trade_date FROM dinfo WHERE di = x.di + {HOLD_DAYS})
                OR tg.trade_date = (SELECT max(trade_date) FROM tg WHERE
                    trade_date <= (SELECT trade_date FROM dinfo WHERE di = x.di + {HOLD_DAYS}))
           ) AS hold_close
    FROM exits x
    JOIN tpath t ON t.sig = x.sig AND t.bar_time = x.exit_ts
    LEFT JOIN (SELECT e.sig, bool_or(dd.close < e.prior_low * 0.98) AS broke
               FROM entry e JOIN dinfo dd ON dd.di BETWEEN e.di + 1 AND e.di + {HOLD_DAYS}
               GROUP BY 1) br ON br.sig = x.sig
    ORDER BY x.sig
    """).df()

    n_danger = c.execute("SELECT count(*) FROM danger").fetchone()[0]
    print(f"标的 {args.target}：危险区日 {n_danger} 个，触发入场并闭环 {len(trades)} 笔")
    if trades.empty:
        return
    trades["base"] = trades["hold_close"] / trades["sig_close"] - 1
    print(f"胜率 {(trades['ret'] > 0).mean()*100:.1f}%  单笔均值 {trades['ret'].mean()*100:+.2f}%  "
          f"中位 {trades['ret'].median()*100:+.2f}%  最差 {trades['ret'].min()*100:+.2f}%")
    print(f"出场分布: {trades['rule'].value_counts().to_dict()}")
    print(f"前底击穿率(5日内收盘-2%): {trades['broke'].mean()*100:.1f}%")
    bt = trades.dropna(subset=["base"])
    print(f"对照(信号日收盘入场持有5日): 均值 {bt['base'].mean()*100:+.2f}%  "
          f"胜率 {(bt['base'] > 0).mean()*100:.1f}% → 分钟择时增益 "
          f"{(bt['ret'] - bt['base']).mean()*100:+.2f}pp/笔")
    trades["year"] = pd.to_datetime(trades["trade_date"]).dt.year
    print("\n分年度:")
    print(trades.groupby("year").agg(n=("ret", "size"), avg=("ret", "mean"),
                                     win=("ret", lambda x: (x > 0).mean()),
                                     broke=("broke", "mean")).round(4).to_string())
    out = f"/tmp/bottom_switch_{args.target}.csv"
    trades.to_csv(out, index=False)
    print(f"\n明细已存 {out}")


if __name__ == "__main__":
    main()
