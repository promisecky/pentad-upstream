"""HPI 四象限日志历史回填（只记录不决策）。

对 etf_dejavu 覆盖期内每个有完整三腿读数的交易日，调用与日更任务同一写入口
`EtfDejavuService.write_quadrant`（单一写者），幂等 INSERT OR REPLACE。
运行：cd backend && .venv/bin/python scripts/backfill_hpi_quadrant.py
"""
from __future__ import annotations

import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.finance.macro.hpi import compute_quadrant, upsert_hpi  # noqa: E402

PENTAD_DB = os.environ.get("PENTAD_DB", "../data/dailyscope.db")


def main() -> None:
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="", help="只回填该日期（含）之后的交易日，默认全量")
    args = ap.parse_args()

    conn = sqlite3.connect(PENTAD_DB)
    from app.finance.data import marketdata_schema

    marketdata_schema.ensure_schema(conn)
    legs = ("510300", "159915", "510880")
    sql = ("SELECT DISTINCT date FROM etf_dejavu WHERE pct_2y IS NOT NULL "
           "AND code IN ({}) ORDER BY date".format(",".join("?" * len(legs))))
    days = [r[0] for r in conn.execute(sql, legs).fetchall()]
    if args.since:
        days = [d for d in days if d >= args.since]
    written = 0
    skipped: list[str] = []
    for d in days:
        row = compute_quadrant(conn, d)
        if row is None:
            have = {r[0] for r in conn.execute(
                "SELECT code FROM etf_dejavu WHERE date=? AND pct_2y IS NOT NULL", (d,)).fetchall()}
            missing = [c for c in legs if c not in have]
            skipped.append(f"{d}(缺{'/'.join(missing)})")
            continue
        upsert_hpi(conn, row)
        written += 1
        if written % 500 == 0:
            conn.commit()
            print(f"  {written}/{len(days)}", flush=True)
    if skipped:
        print(f"跳过 {len(skipped)} 天（腿分位缺失）: {', '.join(skipped[-30:])}")
    conn.commit()
    sig = conn.execute(
        "SELECT SUM(s1), SUM(s2), SUM(split), COUNT(*) FROM fact_macro_hpi_daily").fetchone()
    print(f"回填完成: {written} 天；S1 触发 {sig[0]} 次 / S2 {sig[1]} 次 / SPLIT {sig[2]} 次")
    conn.close()


if __name__ == "__main__":
    main()
