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

from app.finance.marketdata.dejavu import compute_quadrant, upsert_quadrant  # noqa: E402

PENTAD_DB = os.environ.get("PENTAD_DB", "../data/dailyscope.db")


def main() -> None:
    conn = sqlite3.connect(PENTAD_DB)
    from app.finance.data import marketdata_schema

    marketdata_schema.ensure_schema(conn)
    days = [r[0] for r in conn.execute(
        "SELECT DISTINCT date FROM etf_dejavu WHERE code='510300' ORDER BY date").fetchall()]
    written = 0
    for d in days:
        row = compute_quadrant(conn, d)
        if row is None:
            continue
        upsert_quadrant(conn, row)
        written += 1
        if written % 500 == 0:
            conn.commit()
            print(f"  {written}/{len(days)}", flush=True)
    conn.commit()
    sig = conn.execute(
        "SELECT SUM(s1), SUM(s2), SUM(split), COUNT(*) FROM hpi_quadrant_log").fetchone()
    print(f"回填完成: {written} 天；S1 触发 {sig[0]} 次 / S2 {sig[1]} 次 / SPLIT {sig[2]} 次")
    conn.close()


if __name__ == "__main__":
    main()
