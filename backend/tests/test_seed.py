"""预热种子的导出/还原：日期截断、BLOB、缺文件降级与已有表跳过。"""

from __future__ import annotations

import sqlite3
import zlib

from app.application.seed import SeedStore, build
from app.composition import ensure_schemas


def _source(path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    ensure_schemas(conn)
    with conn:
        conn.execute(
            "INSERT INTO etfs (code, name, status) VALUES ('510300', '沪深300ETF', 'active')"
        )
        conn.executemany(
            "INSERT INTO trade_calendar (date) VALUES (?)",
            [("2026-01-05",), ("2026-01-06",)],
        )
        conn.executemany(
            "INSERT INTO etf_daily (date, code, close) VALUES (?, '510300', ?)",
            [("2026-01-05", 4.0), ("2026-01-06", 4.1)],
        )
        conn.execute(
            "INSERT INTO etf_shares (date, code, shares_yi) "
            "VALUES ('2026-01-05', '510300', 10.0)"
        )
        conn.executemany(
            "INSERT INTO fact_macro_daily "
            "(signal_date, hs300_close, hs300_below_ma250, breadth60, breadth_threshold, risk_condition) "
            "VALUES (?, 4000, 0, 0.7, 0.3, 0)",
            [("2026-01-05",), ("2026-01-06",)],
        )
        payload = zlib.compress(b'{"rows":[1]}')
        conn.execute(
            "INSERT INTO ranking_detail_daily "
            "(strategy, signal_date, generated_at, qfq_revision, payload) "
            "VALUES ('attack', '2026-01-05', '2026-01-05 18:30:00', 'q1', ?)",
            (payload,),
        )
        conn.execute(
            "INSERT INTO allweather_state_daily "
            "(date, state_before, state, is_due, is_rebalance, reason, nav, rule_version, created_at) "
            "VALUES ('2026-01-05', 'cash', 'attack', 1, 1, 'initial_buy', 1.0, 'allweather-v1', "
            "'2026-01-05 18:30:00')"
        )
        conn.execute(
            "INSERT INTO app_meta (key, value, updated_at) VALUES ('qfq_revision', 'q1', "
            "'2026-01-05 18:30:00')"
        )
    return conn


def test_build_and_restore_seed(tmp_path):
    src_path = tmp_path / "src.db"
    seed_dir = tmp_path / "seed"
    src = _source(src_path)
    src.close()

    info = build(src_path, seed_dir)
    assert info["cutoff"] == "2026-01-06"
    assert info["tables"]["etf_daily"]["rows"] == 2
    assert info["tables"]["ranking_detail_daily"]["rows"] == 1

    target_path = tmp_path / "target.db"
    target = sqlite3.connect(target_path)
    target.row_factory = sqlite3.Row
    ensure_schemas(target)
    result = SeedStore(seed_dir).restore(target)

    assert result["cutoff"] == "2026-01-06"
    assert result["rows"] > 0
    assert target.execute("SELECT COUNT(*) FROM etf_daily").fetchone()[0] == 2
    # 01-06 在种子截止日之前，保留；种子导出只按 cutoff 截断。
    assert [row[0] for row in target.execute(
        "SELECT signal_date FROM fact_macro_daily ORDER BY signal_date"
    )] == ["2026-01-05", "2026-01-06"]
    payload = target.execute(
        "SELECT payload FROM ranking_detail_daily WHERE signal_date='2026-01-05'"
    ).fetchone()[0]
    assert zlib.decompress(payload) == b'{"rows":[1]}'
    target.close()


def test_restore_skips_missing_files(tmp_path):
    src_path = tmp_path / "src.db"
    seed_dir = tmp_path / "seed"
    src = _source(src_path)
    src.close()
    build(src_path, seed_dir)
    (seed_dir / "etf_daily.csv.gz").unlink()

    target = sqlite3.connect(tmp_path / "target.db")
    target.row_factory = sqlite3.Row
    ensure_schemas(target)
    result = SeedStore(seed_dir).restore(target)
    assert "缺失" in result["skipped"]
    assert target.execute("SELECT COUNT(*) FROM etf_daily").fetchone()[0] == 0
    target.close()


def test_restore_does_not_overwrite_existing_table(tmp_path):
    src_path = tmp_path / "src.db"
    seed_dir = tmp_path / "seed"
    src = _source(src_path)
    src.close()
    build(src_path, seed_dir)

    target = sqlite3.connect(tmp_path / "target.db")
    target.row_factory = sqlite3.Row
    ensure_schemas(target)
    with target:
        target.execute(
            "INSERT INTO etfs (code, name, status) VALUES ('512000', '证券ETF', 'active')"
        )
    result = SeedStore(seed_dir).restore(target)

    assert "etfs" in result["existing"]
    assert [row[0] for row in target.execute("SELECT code FROM etfs")] == ["512000"]
    target.close()
