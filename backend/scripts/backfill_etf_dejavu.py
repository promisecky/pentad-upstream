"""把研究库 dejavu_full（Tushare 分钟档案精确口径）回填进主库 etf_dejavu。

派生列同算：f5=过去5日中位数（T-1 因果）、pct_2y=过去500日分位（历史<200日为空）。
幂等：INSERT OR REPLACE；source 标记 'tushare_min' 与腾讯日更区分。
运行：cd backend && .venv/bin/python scripts/backfill_etf_dejavu.py [--db ../data/dailyscope.db]
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import duckdb
import pandas as pd

RESEARCH_DB = os.environ.get("PENTAD_RESEARCH_DB", "../data/research_intraday.duckdb")
BATCH = 20000


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="../data/dailyscope.db")
    args = ap.parse_args()

    rc = duckdb.connect(RESEARCH_DB, read_only=True)
    df = rc.execute("SELECT code, trade_date, ratio FROM dejavu_full ORDER BY code, trade_date").df()
    rc.close()
    df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.strftime("%Y-%m-%d")

    # 派生列按交易日历对齐：缺数据日占窗口位（rolling 在 NaN 上自然跳过），
    # 避免稀疏票"5日中位"实际跨 5 个月的语义漂移
    cal = sqlite3.connect(args.db)
    tdays = pd.DatetimeIndex(pd.to_datetime(
        [r[0] for r in cal.execute("SELECT date FROM trade_calendar ORDER BY date")]))
    cal.close()

    def derive(code_df: pd.DataFrame) -> pd.DataFrame:
        first, last = code_df["trade_date"].min(), code_df["trade_date"].max()
        span = tdays[(tdays >= pd.Timestamp(first)) & (tdays <= pd.Timestamp(last))]
        ser = code_df.set_index("trade_date")["ratio"].reindex(span.strftime("%Y-%m-%d"))
        f5 = ser.rolling(5, min_periods=3).median().shift(1)
        pct = ser.rolling(500, min_periods=200).rank(pct=True).shift(1)
        out = code_df.copy()
        out["f5"] = f5.reindex(out["trade_date"]).to_numpy()
        out["pct_2y"] = pct.reindex(out["trade_date"]).to_numpy()
        return out

    df = pd.concat([derive(g) for _, g in df.groupby("code")], ignore_index=True)

    conn = sqlite3.connect(args.db)
    from app.finance.data import marketdata_schema

    marketdata_schema.ensure_schema(conn)
    rows = [
        (r.trade_date, r.code, r.ratio,
         None if pd.isna(r.f5) else float(r.f5),
         None if pd.isna(r.pct_2y) else float(r.pct_2y),
         240, "tushare_min")
        for r in df.itertuples()
    ]
    for i in range(0, len(rows), BATCH):
        chunk = rows[i:i + BATCH]
        conn.executemany(
            f"INSERT OR REPLACE INTO {marketdata_schema.T_ETF_DEJAVU} "
            "(date, code, ratio, f5, pct_2y, n_min, source) VALUES (?, ?, ?, ?, ?, ?, ?)",
            chunk)
        print(f"  {min(i + BATCH, len(rows)):,}/{len(rows):,}", flush=True)
    conn.commit()
    n = conn.execute(f"SELECT COUNT(*), MIN(date), MAX(date), COUNT(DISTINCT code) "
                     f"FROM {marketdata_schema.T_ETF_DEJAVU}").fetchone()
    print(f"回填完成: {n[0]:,} 行，{n[1]} ~ {n[2]}，{n[3]} 只")
    conn.close()


if __name__ == "__main__":
    main()
