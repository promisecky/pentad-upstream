"""把 shadow 修复后的 qfq OHLC/事件/状态显式导入生产（L1，事务+备份）。

生产 etf_daily 是原始事实表，prod_shadow 只导入派生表；这里沿用 raw_close 的
precedent：本地导出小 sqlite，生产 ATTACH 后只 UPDATE 已存在的 (code,date)，
绝不插入生产没有的 bar；失败回滚，成功后 bump qfq_revision/read models。

用法:
    ../.venv/bin/python scripts/import_qfq_repair.py export \
        --db /tmp/pentad-shadow/home/dailyscope.db --out /tmp/qfq_repair.sqlite
    ../.venv/bin/python scripts/import_qfq_repair.py import \
        --source /tmp/qfq_repair.sqlite --db ~/.dailyscope/dailyscope.db --yes
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from domains.shared import cache as read_model
from domains.shared.config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS adjust_event (
    code TEXT, ex_date TEXT, kind TEXT, factor REAL, offset REAL,
    source TEXT, evidence_json TEXT, detected_at TEXT,
    applied_at TEXT, applied_factor REAL, applied_offset REAL,
    basis_version TEXT, note TEXT,
    PRIMARY KEY (code, ex_date)
);
CREATE TABLE IF NOT EXISTS adjust_state (
    code TEXT PRIMARY KEY, basis_kind TEXT, basis_version TEXT,
    basis_at TEXT, last_audit_at TEXT, last_audit_end TEXT,
    pending_reason TEXT, note TEXT
);
CREATE TABLE IF NOT EXISTS qfq_bar (
    code TEXT NOT NULL, date TEXT NOT NULL,
    open REAL, close REAL, high REAL, low REAL,
    PRIMARY KEY (code, date)
);
CREATE TABLE IF NOT EXISTS repair_meta (key TEXT PRIMARY KEY, value TEXT);
"""


def _connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=10000")
    return conn


def export_repair(db_path: str, out_path: str, codes: list[str] | None = None) -> dict[str, int]:
    out = Path(out_path)
    if out.exists():
        out.unlink()
    conn = _connect(str(out))
    try:
        conn.executescript(SCHEMA)
        conn.execute("ATTACH DATABASE ? AS src", (db_path,))
        conn.execute(
            "INSERT INTO adjust_event SELECT code, ex_date, kind, factor, offset, source, "
            "evidence_json, detected_at, applied_at, applied_factor, applied_offset, "
            "basis_version, note FROM src.etf_adjust_event"
        )
        conn.execute(
            "INSERT INTO adjust_state SELECT code, basis_kind, basis_version, basis_at, "
            "last_audit_at, last_audit_end, pending_reason, note FROM src.etf_adjust_state"
        )
        where = "WHERE s.basis_kind='source_full_repair'"
        params: list[Any] = []
        if codes:
            marks = ",".join("?" for _ in codes)
            where += f" AND d.code IN ({marks})"
            params.extend(codes)
        conn.execute(
            f"INSERT INTO qfq_bar SELECT d.code, d.date, d.open, d.close, d.high, d.low "
            f"FROM src.etf_daily d JOIN src.etf_adjust_state s ON s.code=d.code {where}",
            params,
        )
        for key in ("qfq_revision", "adjust_rebuild_since", "adjust_last_full_repair_at"):
            row = conn.execute("SELECT value FROM src.app_meta WHERE key=?", (key,)).fetchone()
            if row:
                conn.execute("INSERT INTO repair_meta (key, value) VALUES (?, ?)", (key, row["value"]))
        conn.commit()
        return {
            "events": conn.execute("SELECT COUNT(*) FROM adjust_event").fetchone()[0],
            "states": conn.execute("SELECT COUNT(*) FROM adjust_state").fetchone()[0],
            "qfq_bars": conn.execute("SELECT COUNT(*) FROM qfq_bar").fetchone()[0],
        }
    finally:
        conn.close()


def _backup(conn: sqlite3.Connection, db_path: str) -> str:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = f"{db_path}.bak-qfq-{stamp}"
    target = sqlite3.connect(backup)
    try:
        conn.backup(target)
    finally:
        target.close()
    return backup


def import_repair(source_path: str, db_path: str) -> dict[str, Any]:
    conn = _connect(db_path)
    backup = _backup(conn, db_path)
    try:
        conn.execute("ATTACH DATABASE ? AS qsrc", (source_path,))
        conn.execute("BEGIN IMMEDIATE")
        # 生产旧库本来就有 53 行 pre-2015 的 qfq 因子异常负价；只拒绝“新增”负价。
        negative_before = conn.execute(
            "SELECT COUNT(*) FROM etf_daily WHERE close <= 0 OR open <= 0 OR high <= 0 OR low <= 0"
        ).fetchone()[0]
        conn.execute(
            "UPDATE etf_daily AS d SET "
            "open=COALESCE(q.open, d.open), close=COALESCE(q.close, d.close), "
            "high=COALESCE(q.high, d.high), low=COALESCE(q.low, d.low) "
            "FROM qsrc.qfq_bar AS q WHERE q.code=d.code AND q.date=d.date"
        )
        qfq_rows = conn.execute("SELECT changes()").fetchone()[0]
        conn.execute(
            "INSERT OR REPLACE INTO etf_adjust_event "
            "(code, ex_date, kind, factor, offset, source, evidence_json, detected_at, "
            " applied_at, applied_factor, applied_offset, basis_version, note) "
            "SELECT code, ex_date, kind, factor, offset, source, evidence_json, detected_at, "
            "applied_at, applied_factor, applied_offset, basis_version, note FROM qsrc.adjust_event"
        )
        conn.execute(
            "INSERT OR REPLACE INTO etf_adjust_state "
            "(code, basis_kind, basis_version, basis_at, last_audit_at, last_audit_end, "
            " pending_reason, note) "
            "SELECT code, basis_kind, basis_version, basis_at, last_audit_at, last_audit_end, "
            "pending_reason, note FROM qsrc.adjust_state"
        )
        meta = {row["key"]: row["value"] for row in conn.execute("SELECT * FROM qsrc.repair_meta")}
        for key in ("qfq_revision", "adjust_rebuild_since", "adjust_last_full_repair_at"):
            if meta.get(key):
                conn.execute(
                    "INSERT INTO app_meta (key, value, updated_at) VALUES (?, ?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                    (key, meta[key], datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                )
        negative_after = conn.execute(
            "SELECT COUNT(*) FROM etf_daily WHERE close <= 0 OR open <= 0 OR high <= 0 OR low <= 0"
        ).fetchone()[0]
        pending = conn.execute(
            "SELECT COUNT(*) FROM etf_adjust_event e JOIN etf_adjust_state s ON s.code=e.code "
            "WHERE e.applied_at IS NULL AND s.basis_kind='source_full_repair'"
        ).fetchone()[0]
        if negative_after > negative_before or pending:
            conn.rollback()
            raise RuntimeError(
                f"verification failed: negative {negative_before}->{negative_after} pending_events={pending}"
            )
        conn.commit()
        read_model.bump_read_models(conn)
        return {
            "backup": backup,
            "qfq_rows": qfq_rows,
            "events": conn.execute("SELECT COUNT(*) FROM etf_adjust_event").fetchone()[0],
            "states": conn.execute("SELECT COUNT(*) FROM etf_adjust_state").fetchone()[0],
            "qfq_revision": meta.get("qfq_revision"),
            "rebuild_since": meta.get("adjust_rebuild_since"),
            "negative_before": negative_before,
            "negative_after": negative_after,
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    exp = sub.add_parser("export")
    exp.add_argument("--db", required=True)
    exp.add_argument("--out", required=True)
    exp.add_argument("--codes", nargs="*")
    imp = sub.add_parser("import")
    imp.add_argument("--source", required=True)
    imp.add_argument("--db", default=DB_PATH)
    imp.add_argument("--yes", action="store_true")
    args = parser.parse_args()
    if args.command == "export":
        print(export_repair(args.db, args.out, args.codes))
        return
    if not args.yes:
        raise SystemExit("refusing to import qfq repair without --yes")
    print(import_repair(args.source, args.db))


if __name__ == "__main__":
    main()
