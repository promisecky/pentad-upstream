"""HPI 象限事实层：经 macro_api 门面测试 S1/S2/SPLIT 口径、缺腿跳过与旧表迁移。

分层约束：不 import `app.finance.macro.*` 内部——写入走 `MacroWriter.write_hpi`，
读取走 `MacroReader.hpi_series`；数据播种用 conftest 临时库的线程级共享连接。
"""

from __future__ import annotations

from app.composition import ensure_schemas
from app.core.db import get_conn
from app.finance.macro_api import get_macro_reader, get_macro_writer

LEGS = ("510300", "159915", "510880")


def _seed_legs(conn, day: str, herd: dict[str, float | None]) -> None:
    """三腿各 70 个交易日收盘（1.0→2.0 线性，末日=2.0 → pos=1.0）+ 当日 pct_2y。"""
    days = [f"2026-09-{d:02d}" for d in range(1, 29)] + [f"2026-10-{d:02d}" for d in range(1, 29)]
    days += [f"2026-11-{d:02d}" for d in range(1, 13)] + [day]
    for code in LEGS:
        closes = [1.0 + i * (1.0 / (len(days) - 1)) for i in range(len(days))]
        for d, c in zip(days, closes):
            conn.execute("INSERT OR REPLACE INTO etf_daily (date, code, close) VALUES (?, ?, ?)",
                         (d, code, c))
        conn.execute(
            "INSERT OR REPLACE INTO etf_dejavu (date, code, ratio, f5, pct_2y, n_min, source) "
            "VALUES (?,?,?,?,?,?,?)", (day, code, 0.5, 0.4, herd.get(code), 240, "test"))
    conn.commit()


def setup_module(_mod) -> None:
    conn = get_conn()
    ensure_schemas(conn)


def test_write_hpi_and_series():
    conn = get_conn()
    day = "2026-11-13"
    # 进攻腿高位共识（pos=1.0>0.8 & herd>0.9 → S1）；指数腿共识 0.95 但 pos=1.0（非低位 → S2=0）；
    # SPLIT：idx_herd>0.9 且 min(off,def)=0.30<0.5
    _seed_legs(conn, day, {"510300": 0.95, "159915": 0.95, "510880": 0.30})
    assert get_macro_writer().write_hpi(day) is True
    rows = get_macro_reader().hpi_series(None, 10)
    row = next(r for r in rows if r["date"] == day)
    assert row["s1"] == 1 and row["s2"] == 0 and row["split"] == 1
    assert abs(row["idx_pos"] - 1.0) < 1e-9


def test_missing_leg_writes_nothing():
    conn = get_conn()
    day = "2026-11-27"  # 周五，避开上一用例日期
    _seed_legs(conn, day, {"510300": 0.95, "159915": 0.95, "510880": None})
    assert get_macro_writer().write_hpi(day) is False
    assert not [r for r in get_macro_reader().hpi_series(None, 5000) if r["date"] == day]


def test_market_herd_fraction():
    conn = get_conn()
    day = "2026-12-01"
    _seed_legs(conn, day, {"510300": 0.50, "159915": 0.50, "510880": 0.50})
    # 追加 7 只非腿票：2 只 pct>0.9 → mkt_hf = 2/7（分母含三腿共 10 只）
    for i, pct in enumerate((0.95, 0.95, 0.10, 0.10, 0.10, 0.10, 0.10)):
        conn.execute(
            "INSERT OR REPLACE INTO etf_dejavu (date, code, ratio, f5, pct_2y, n_min, source) "
            "VALUES (?,?,?,?,?,?,?)", (day, f"9{i:05d}", 0.5, 0.4, pct, 240, "test"))
    conn.commit()
    assert get_macro_writer().write_hpi(day) is True
    row = next(r for r in get_macro_reader().hpi_series(None, 5000) if r["date"] == day)
    assert abs(row["mkt_hf"] - 2 / 10) < 1e-9 and row["mkt_n"] == 10


def test_legacy_table_migrated_on_schema_init():
    """旧 hpi_quadrant_log（初代无 mkt 列）在 ensure_schemas 时迁入新表并删除。"""
    conn = get_conn()
    conn.execute(
        "CREATE TABLE IF NOT EXISTS hpi_quadrant_log (date TEXT PRIMARY KEY, idx_pos REAL,"
        " idx_herd REAL, off_pos REAL, off_herd REAL, def_pos REAL, def_herd REAL,"
        " s1 INTEGER, s2 INTEGER, split INTEGER, generated_at TEXT)")
    conn.execute("INSERT OR REPLACE INTO hpi_quadrant_log VALUES ('2026-11-20',0.1,0.9,0.5,0.2,0.9,0.1,0,1,0,'x')")
    conn.commit()
    ensure_schemas(conn)
    assert conn.execute("SELECT name FROM sqlite_master WHERE name='hpi_quadrant_log'").fetchone() is None
    row = conn.execute(
        "SELECT date, mkt_hf, mkt_n, s2 FROM fact_macro_hpi_daily WHERE date='2026-11-20'").fetchone()
    assert row is not None and row[3] == 1
