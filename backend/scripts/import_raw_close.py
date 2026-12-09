"""raw_close 导出/导入：生产只补新列，不覆盖任何原始行情。

用法（本地 shadow 导出）：
    ../.venv/bin/python scripts/import_raw_close.py export \
        --db /tmp/pentad-shadow/home/dailyscope.db --out /tmp/raw_close.sqlite

用法（生产导入，目标库由 DAILYSCOPE_HOME 决定）：
    ../.venv/bin/python scripts/import_raw_close.py import \
        --source /tmp/raw_close.sqlite --yes
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from domains.marketdata.repositories import daily as daily_repo


def export_raw_close(db_path: str, out_path: str) -> int:
    out = Path(out_path)
    if out.exists():
        out.unlink()
    conn = sqlite3.connect(str(out))
    try:
        conn.execute("ATTACH DATABASE ? AS src", (db_path,))
        conn.execute(
            "CREATE TABLE raw_close (code TEXT NOT NULL, date TEXT NOT NULL, "
            "raw_close REAL NOT NULL, PRIMARY KEY (code, date))"
        )
        conn.execute(
            "INSERT INTO raw_close SELECT code, date, raw_close FROM src.etf_daily "
            "WHERE raw_close IS NOT NULL"
        )
        conn.commit()
        conn.execute("ANALYZE")
        conn.commit()
        return int(conn.execute("SELECT COUNT(*) FROM raw_close").fetchone()[0])
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    exp = sub.add_parser("export", help="从源库导出 raw_close")
    exp.add_argument("--db", required=True)
    exp.add_argument("--out", required=True)
    imp = sub.add_parser("import", help="把 raw_close 合并进当前 DAILYSCOPE_HOME 库")
    imp.add_argument("--source", required=True)
    imp.add_argument("--yes", action="store_true", help="确认真实写入")
    args = parser.parse_args()

    if args.command == "export":
        rows = export_raw_close(args.db, args.out)
        print(f"raw_close exported: {rows} rows -> {args.out}")
        return
    if not args.yes:
        raise SystemExit("refusing to write raw_close without --yes")
    result = daily_repo.import_raw_closes(args.source)
    print(
        f"raw_close imported: source={result['source']} "
        f"filled {result['before']} -> {result['after']}"
    )


if __name__ == "__main__":
    main()
