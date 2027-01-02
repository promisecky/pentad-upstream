"""历史分时 breadth60 重建（只读研究）：从 pentad-minutes 的分钟档案还原 2011 年以来的
每分钟市场广度（价格高于自身 MA60 的股票型 ETF 占比），口径与线上 fact_macro_intraday 一致。

用途：
1. --validate：用本地库最近 14 天的 fact_macro_intraday 逐分钟校验重建口径（平均绝对差/相关系数）；
2. 默认：把全历史分钟广度写入研究库 research_intraday.duckdb 的 breadth_minute 表，
   供触底切换规则与高频因子回测使用。

口径（与 finance/macro 盘中快照一致）：
-  universe = is_equity_etf（fund_type='指数型-股票' 且 etf_category.category 不在 cross_border/bond；
   未分类代码回退名称正则）；
-  每只的 MA60 = 过去 60 个交易日日线收盘（由分钟档案自足生成，不依赖主库日线，规避 510300 截断缺陷）；
-  每分钟 above = 价 > MA60 的只数，below = 价 < MA60，valid = above + below，breadth60 = above / valid。

运行：cd backend && .venv/bin/python scripts/research_intraday_breadth.py [--validate]
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys

import duckdb

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.finance.classification_api import is_equity_etf  # noqa: E402  统一权益池口径

MINUTES_DB = os.environ.get(
    "PENTAD_MINUTES_DB", "/Users/huangcheng/Desktop/workspace/pentad-minutes/etf_minute.duckdb")
PENTAD_DB = os.environ.get("PENTAD_DB", "../data/dailyscope.db")
RESEARCH_DB = os.environ.get("PENTAD_RESEARCH_DB", "../data/research_intraday.duckdb")

def load_universe() -> list[str]:
    """按 is_equity_etf 统一口径从主库取当前股票型 ETF 全集（校验窗口用当前 universe）。"""
    conn = sqlite3.connect(f"file:{PENTAD_DB}?mode=ro", uri=True)
    rows = conn.execute(
        "SELECT e.code, e.fund_type, e.name, c.category FROM etfs e "
        "LEFT JOIN etf_category c ON c.code = e.code WHERE e.status = 'active'"
    ).fetchall()
    conn.close()
    return [code for code, fund_type, name, category in rows
            if is_equity_etf(fund_type, category, name)]


def build_breadth(codes: list[str], start: str | None = None):
    """分钟档案 → 每分钟 breadth60 的 DataFrame（聚合后仅约百万行，可安全驻内存）。"""
    conn = duckdb.connect(MINUTES_DB, read_only=True)
    conn.execute("CREATE TEMP TABLE uni AS SELECT * FROM (VALUES " +
                 ",".join(f"('{x}')" for x in codes) + ") t(code)")
    sql = f"""
    WITH dclose AS (
        SELECT code, trade_date, close::DOUBLE AS dclose FROM (
            SELECT code, trade_date, close,
                   ROW_NUMBER() OVER (PARTITION BY code, trade_date ORDER BY bar_time DESC) rn
            FROM minute_bars) WHERE rn = 1),
    ma AS (
        SELECT code, trade_date,
               AVG(dclose) OVER w AS ma60,
               COUNT(dclose) OVER w AS n60
        FROM dclose WINDOW w AS (PARTITION BY code ORDER BY trade_date
                                 ROWS BETWEEN 60 PRECEDING AND 1 PRECEDING))
    SELECT m.trade_date, m.bar_time,
           SUM(CASE WHEN m.close > a.ma60 THEN 1 ELSE 0 END)::int AS above,
           SUM(CASE WHEN m.close < a.ma60 THEN 1 ELSE 0 END)::int AS below
    FROM minute_bars m JOIN ma a ON a.code = m.code AND a.trade_date = m.trade_date
    JOIN uni u ON u.code = m.code
    WHERE a.n60 = 60 {'AND m.trade_date >= ?' if start else ''}
    GROUP BY 1, 2 ORDER BY 1, 2
    """
    df = conn.sql(sql, params=[start] if start else []).df()
    conn.close()
    return df


def validate() -> None:
    """与本地 fact_macro_intraday 逐分钟对拍。"""
    codes = load_universe()
    print(f"universe {len(codes)} 只；重建最近 14 天分钟广度…")
    recon = build_breadth(codes, start="2026-12-14")
    recon["trade_date"] = recon["trade_date"].astype(str)
    recon["minute"] = recon["bar_time"].dt.strftime("%H:%M")
    recon["breadth60"] = recon["above"] / (recon["above"] + recon["below"])

    conn = sqlite3.connect(f"file:{PENTAD_DB}?mode=ro", uri=True)
    prod = conn.execute(
        "SELECT trade_date, ts, above, below, breadth60 FROM fact_macro_intraday"
    ).fetchall()
    conn.close()
    import pandas as pd
    p = pd.DataFrame(prod, columns=["trade_date", "ts", "p_above", "p_below", "p_breadth"])
    p["minute"] = p["ts"].str[-8:-3]
    p = p.sort_values(["trade_date", "ts"]).groupby(["trade_date", "minute"], as_index=False).last()

    j = p.merge(recon[["trade_date", "minute", "above", "below", "breadth60"]],
                on=["trade_date", "minute"], how="inner")
    print(f"可对齐分钟样本: {len(j)}")
    if len(j) == 0:
        return
    diff = (j["breadth60"] - j["p_breadth"]).abs()
    print(f"breadth60 平均绝对差: {diff.mean():.4f}  中位: {diff.median():.4f}  P95: {diff.quantile(.95):.4f}")
    print(f"above 计数平均绝对差: {(j['above'] - j['p_above']).abs().mean():.1f}"
          f"  below: {(j['below'] - j['p_below']).abs().mean():.1f}")
    print(f"相关系数: {j['breadth60'].corr(j['p_breadth']):.4f}")
    bad = j[diff > 0.05]
    if len(bad):
        print("差异>5pp 的样本（前10）:")
        print(bad[["trade_date", "minute", "above", "p_above", "below", "p_below",
                   "breadth60", "p_breadth"]].head(10).to_string(index=False))


def persist() -> None:
    """全历史分钟广度落研究库。"""
    codes = load_universe()
    print(f"universe {len(codes)} 只；全历史重建（预计数分钟）…")
    df = build_breadth(codes)
    df["breadth60"] = df["above"] / (df["above"] + df["below"])
    out = duckdb.connect(RESEARCH_DB)
    out.register("df", df)
    out.execute("CREATE OR REPLACE TABLE breadth_minute AS "
                "SELECT trade_date, bar_time, above, below, breadth60 FROM df")
    n = out.execute("SELECT COUNT(*), MIN(trade_date), MAX(trade_date) FROM breadth_minute").fetchone()
    print(f"breadth_minute: {n[0]:,} 行，{n[1]} ~ {n[2]} → {RESEARCH_DB}")
    out.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--validate", action="store_true", help="只跑与线上口径的对拍")
    args = ap.parse_args()
    if args.validate:
        validate()
    else:
        persist()
