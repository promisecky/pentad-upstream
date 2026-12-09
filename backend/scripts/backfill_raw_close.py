"""回填 etf_daily.raw_close（未复权收盘），供 AUM/成交额使用。

qfq close 适合收益/MA/动量；但现金分红会让历史 qfq 价格低于真实成交价，
`qfq_close × 原始份额` 会低估历史 AUM/成交额。这里按标的拉取一次未复权日线，
只写 raw_close，不改变 qfq 列。

示例：
    ../.venv/bin/python scripts/backfill_raw_close.py --start 2013-01-01
    ../.venv/bin/python scripts/backfill_raw_close.py --start 2013-01-01 --codes 510880,515180
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from concurrent.futures import ThreadPoolExecutor, as_completed

from domains.marketdata.repositories import daily as daily_repo
from domains.marketdata.sources import kline
from domains.shared.db import get_conn

DEFAULT_START = "2013-01-01"
DEFAULT_WORKERS = 4


def _codes(conn: sqlite3.Connection, start: str, end: str) -> list[str]:
    return [
        str(row[0])
        for row in conn.execute(
            "SELECT DISTINCT code FROM etf_daily WHERE date BETWEEN ? AND ? AND close IS NOT NULL ORDER BY code",
            (start, end),
        )
    ]


def _one(code: str, start: str, end: str) -> tuple[str, int, str | None]:
    try:
        bars = kline.fetch_kline(code, start_date=start, end_date=end, fq="")
    except Exception as exc:  # noqa: BLE001 - 单只失败继续，最后汇总
        return code, 0, f"{type(exc).__name__}: {exc}"
    values = {
        str(bar["date"])[:10]: float(bar["close"])
        for bar in bars
        if bar.get("date") and bar.get("close") is not None
    }
    return code, daily_repo.update_raw_closes(code, values), None


def _run_pass(codes: list[str], start: str, end: str, workers: int) -> tuple[int, int, list[str]]:
    """跑一轮；返回 (成功写入行数, 失败数, 错误样本)。"""
    done = rows = failed = 0
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_one, code, start, end): code for code in codes}
        for future in as_completed(futures):
            code, written, error = future.result()
            done += 1
            rows += written
            if error:
                failed += 1
                if len(errors) < 10:
                    errors.append(f"{code}: {error}")
            if done % 25 == 0 or done == len(codes):
                print(f"  {done}/{len(codes)} rows={rows} failed={failed}", flush=True)
    return rows, failed, errors


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default=DEFAULT_START)
    parser.add_argument("--end", default=None)
    parser.add_argument("--codes", help="逗号分隔；默认窗口内全部标的")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    parser.add_argument("--passes", type=int, default=2, help="对仍有缺口的标的自动重试的轮数")
    args = parser.parse_args()

    conn = get_conn()
    end = args.end or str(conn.execute("SELECT MAX(date) FROM etf_daily").fetchone()[0])[:10]
    codes = args.codes.split(",") if args.codes else _codes(conn, args.start, end)
    if args.limit:
        codes = codes[: args.limit]
    scope = set(codes)
    print(f"raw_close: {len(codes)} codes {args.start}..{end}", flush=True)

    started = time.perf_counter()
    pending = codes
    total_rows = total_failed = 0
    for attempt in range(1, max(args.passes, 1) + 1):
        if not pending:
            break
        print(f"  pass {attempt}: {len(pending)} codes", flush=True)
        rows, failed, errors = _run_pass(pending, args.start, end, args.workers)
        total_rows += rows
        total_failed += failed
        for item in errors:
            print("  ERR", item)
        if attempt < args.passes:
            missing = set(daily_repo.raw_close_missing_codes(args.start, end))
            pending = [code for code in pending if code in missing]

    remaining = [code for code in daily_repo.raw_close_missing_codes(args.start, end) if code in scope]
    print(
        f"raw_close done: codes={len(codes)} rows={total_rows} failed={total_failed} "
        f"remaining_with_gaps={len(remaining)} elapsed={time.perf_counter()-started:.1f}s"
    )
    if remaining:
        print("  gaps:", ",".join(remaining[:40]))


if __name__ == "__main__":
    main()
