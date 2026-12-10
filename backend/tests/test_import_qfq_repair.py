"""qfq 修复 L1 导出/导入: 只更新已存在行, 导入事件/状态与版本。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from scripts import import_qfq_repair


def _schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE etf_daily (
            date TEXT NOT NULL, code TEXT NOT NULL,
            open REAL, close REAL, high REAL, low REAL, volume REAL, raw_close REAL,
            PRIMARY KEY (date, code)
        );
        CREATE TABLE app_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE api_read_model (
            key TEXT PRIMARY KEY, revision TEXT NOT NULL, generated_at TEXT NOT NULL, payload BLOB NOT NULL
        );
        CREATE TABLE etf_adjust_event (
            code TEXT NOT NULL, ex_date TEXT NOT NULL, kind TEXT NOT NULL,
            factor REAL NOT NULL DEFAULT 1.0, offset REAL NOT NULL DEFAULT 0.0,
            source TEXT NOT NULL, evidence_json TEXT, detected_at TEXT NOT NULL,
            applied_at TEXT, applied_factor REAL, applied_offset REAL,
            basis_version TEXT, note TEXT, PRIMARY KEY (code, ex_date)
        );
        CREATE TABLE etf_adjust_state (
            code TEXT PRIMARY KEY, basis_kind TEXT NOT NULL, basis_version TEXT NOT NULL,
            basis_at TEXT NOT NULL, last_audit_at TEXT, last_audit_end TEXT,
            pending_reason TEXT, note TEXT
        );
        """
    )


def test_export_import_updates_only_existing_and_carries_events(tmp_path: Path) -> None:
    source = tmp_path / "source.db"
    target = tmp_path / "target.db"
    out = tmp_path / "repair.sqlite"
    src = sqlite3.connect(source)
    _schema(src)
    with src:
        src.execute(
            "INSERT INTO etf_daily VALUES ('2026-11-27','512700',1.588,1.588,1.588,1.588,100,1.638)"
        )
        src.execute(
            "INSERT INTO etf_adjust_event VALUES "
            "('512700','2026-12-01','cash_dividend',1.0,-0.05,'full_repair',NULL,"
            "'2026-12-11 00:00:00','2026-12-11 00:00:00',1.0,-0.05,'v1',NULL)"
        )
        src.execute(
            "INSERT INTO etf_adjust_state VALUES "
            "('512700','source_full_repair','v1','2026-12-11 00:00:00',NULL,NULL,NULL,NULL)"
        )
        src.execute(
            "INSERT INTO app_meta VALUES ('qfq_revision','v1','2026-12-11 00:00:00')"
        )
        src.execute(
            "INSERT INTO app_meta VALUES ('adjust_rebuild_since','2026-11-27','2026-12-11 00:00:00')"
        )
    src.close()

    tgt = sqlite3.connect(target)
    _schema(tgt)
    with tgt:
        tgt.execute(
            "INSERT INTO etf_daily VALUES ('2026-11-27','512700',1.638,1.638,1.638,1.638,100,1.638)"
        )
    tgt.close()

    exported = import_qfq_repair.export_repair(str(source), str(out))
    result = import_qfq_repair.import_repair(str(out), str(target))

    assert exported == {"events": 1, "states": 1, "qfq_bars": 1}
    assert result["qfq_rows"] == 1
    conn = sqlite3.connect(target)
    try:
        row = conn.execute("SELECT close, raw_close FROM etf_daily WHERE code='512700'").fetchone()
        assert row == (1.588, 1.638)
        assert conn.execute("SELECT COUNT(*) FROM etf_adjust_event").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM etf_adjust_state").fetchone()[0] == 1
    finally:
        conn.close()
    assert Path(result["backup"]).exists()
