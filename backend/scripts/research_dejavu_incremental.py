"""dejavu 增量补算（只读研究→主表回填）：只算指定日期之后的 code-day。

场景：daily 采集（腾讯/东财）把新交易日并入 catalog 后，避免 25 分钟全量重算，
只对 ≥since 的日期逐票算 ratio，并按交易日历窗口补 f5/pct_2y，双写：
- research_intraday.duckdb:dejavu_full（研究序列，滚动窗口在其上重算）
- dailyscope.db:etf_dejavu（产品表，INSERT OR REPLACE）

运行：cd backend && .venv/bin/python scripts/research_dejavu_incremental.py --since 2026-12-29
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import warnings

import duckdb
import pandas as pd

warnings.filterwarnings("ignore")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from research_dejavu_full import compute_code  # noqa: E402

MINUTES_DB = os.environ.get(
    "PENTAD_MINUTES_DB", "/Users/huangcheng/Desktop/workspace/pentad-minutes/etf_minute.duckdb")
PENTAD_DB = os.environ.get("PENTAD_DB", "../data/dailyscope.db")
RESEARCH_DB = os.path.abspath(os.environ.get("PENTAD_RESEARCH_DB", "../data/research_intraday.duckdb"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="2026-12-29")
    args = ap.parse_args()

    mc = duckdb.connect(MINUTES_DB, read_only=True)
    mc.execute("SET memory_limit='8GB'")
    mc.execute("SET threads=4")
    mc.execute("SET preserve_insertion_order=false")
    # 枚举 code 走不去重视图：minute_bars 的窗口去重在无 code 谓词时要全表排序，会 OOM
    codes = [r[0] for r in mc.execute(
        f"SELECT DISTINCT code FROM minute_bars_raw WHERE trade_date >= DATE '{args.since}' ORDER BY code").fetchall()]
    print(f"待算 {len(codes)} 只（≥{args.since}）")
    frames = []
    for i, code in enumerate(codes):
        df = mc.execute(f"""
            SELECT trade_date, bar_time, vol, amount, low, high, close FROM minute_bars
            WHERE code='{code}' AND trade_date >= DATE '{args.since}'
              AND (bar_time::TIME < TIME '11:30:00'
                   OR (bar_time::TIME >= TIME '13:00:00' AND bar_time::TIME < TIME '15:00:00'))""").df()
        if df.empty:
            continue
        res = compute_code(df)
        if res.empty:
            continue
        res["code"] = code
        frames.append(res)
        if (i + 1) % 300 == 0:
            print(f"  {i+1}/{len(codes)}", flush=True)
    mc.close()
    new = pd.concat(frames, ignore_index=True)
    new["trade_date"] = pd.to_datetime(new["trade_date"])
    print(f"新算 code-day: {len(new):,}，ratio=0 占比 {(new['ratio'] == 0).mean()*100:.0f}%")

    # 写研究库 dejavu_full（替换 ≥since 部分后重算滚动列）
    rc = duckdb.connect(RESEARCH_DB)
    rc.execute("DELETE FROM dejavu_full WHERE trade_date >= ?", [pd.Timestamp(args.since)])
    rc.register("new", new[["code", "trade_date", "ratio"]])
    rc.execute("INSERT INTO dejavu_full SELECT code, trade_date, ratio, NULL FROM new")
    full = rc.execute("SELECT code, trade_date, ratio FROM dejavu_full ORDER BY code, trade_date").df()
    rc.close()
    g = full.groupby("code")["ratio"]
    full["f5"] = g.transform(lambda s: s.rolling(5, min_periods=3).median().shift(1))
    full["pct_2y"] = g.transform(lambda s: s.rolling(500, min_periods=200).rank(pct=True).shift(1))
    rc = duckdb.connect(RESEARCH_DB)
    rc.register("full_df", full)
    rc.execute("CREATE OR REPLACE TABLE dejavu_full AS "
               "SELECT code, trade_date, ratio, f5 FROM full_df")
    rc.close()

    # 产品表：只回写 ≥since 的行（f5/pct 用主库日历窗口）
    conn = sqlite3.connect(PENTAD_DB)
    upd = full[full["trade_date"] >= pd.Timestamp(args.since)].dropna(subset=["f5", "pct_2y"])
    rows = [(r.trade_date.strftime("%Y-%m-%d"), r.code, r.ratio, r.f5, r.pct_2y, 240, "incremental")
            for r in upd.itertuples()]
    conn.executemany(
        "INSERT OR REPLACE INTO etf_dejavu (date, code, ratio, f5, pct_2y, n_min, source) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
    conn.commit()
    r = conn.execute("SELECT COUNT(*), COUNT(DISTINCT code), MAX(date), "
                     "SUM(CASE WHEN pct_2y IS NOT NULL THEN 1 ELSE 0 END) FROM etf_dejavu").fetchone()
    print(f"etf_dejavu 现状: {r[0]:,} 行 / {r[1]} 只 / 最新 {r[2]} / 带分位 {r[3]:,}")
    conn.close()


if __name__ == "__main__":
    main()
