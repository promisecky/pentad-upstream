"""512700 银行ETF南方分红回归: 全历史 qfq 修复不再产生假的 -4.33% 日。"""

from __future__ import annotations

from domains.marketdata.repositories import adjustments as adjust_repo
from domains.shared.db import get_conn
from scripts import repair_qfq


def _bar(date: str, close: float) -> dict:
    return {
        "date": date,
        "open": close,
        "high": close * 1.001,
        "low": close * 0.999,
        "close": close,
        "volume": 100.0,
    }


def test_repair_512700_uses_source_qfq_and_records_dividend() -> None:
    conn = get_conn()
    local = {
        "2026-11-27": (1.638, 1.638),
        "2026-11-30": (1.567, 1.617),  # 本地只复权了 11-30 这一根
        "2026-12-01": (1.574, 1.574),
        "2026-12-02": (1.568, 1.568),
        "2026-12-03": (1.565, 1.565),
    }
    with conn:
        conn.executemany(
            "INSERT INTO etf_daily (date, code, open, close, high, low, volume, raw_close) "
            "VALUES (?, '512700', ?, ?, ?, ?, 100.0, ?)",
            [(d, c, c, c, c, raw) for d, (c, raw) in local.items()],
        )
    source_qfq = [
        _bar("2026-11-27", 1.588),
        _bar("2026-11-30", 1.567),
        _bar("2026-12-01", 1.574),
        _bar("2026-12-02", 1.568),
        _bar("2026-12-03", 1.565),
    ]
    source_raw = [
        _bar("2026-11-27", 1.638),
        _bar("2026-11-30", 1.617),
        _bar("2026-12-01", 1.574),
        _bar("2026-12-02", 1.568),
        _bar("2026-12-03", 1.565),
    ]

    result = repair_qfq.repair_code(conn, "512700", source_qfq, source_raw)

    rows = {
        row["date"]: dict(row)
        for row in conn.execute("SELECT * FROM etf_daily WHERE code='512700' ORDER BY date")
    }
    assert result["status"] == "repaired"
    assert abs(rows["2026-11-27"]["close"] - 1.588) < 1e-9
    assert abs(rows["2026-11-30"]["close"] - 1.567) < 1e-9
    assert abs(rows["2026-12-01"]["close"] - 1.574) < 1e-9
    assert rows["2026-11-30"]["raw_close"] == 1.617

    ret_1130 = rows["2026-11-30"]["close"] / rows["2026-11-27"]["close"] - 1
    ret_1201 = rows["2026-12-01"]["close"] / rows["2026-11-30"]["close"] - 1
    assert -0.015 < ret_1130 < -0.010
    assert 0.003 < ret_1201 < 0.006

    event = conn.execute(
        "SELECT * FROM etf_adjust_event WHERE code='512700' AND ex_date='2026-12-01'"
    ).fetchone()
    assert event is not None
    assert event["kind"] == "cash_dividend"
    assert abs(event["offset"] + 0.05) < 1e-9
    assert event["applied_at"]
    assert adjust_repo.get_state(conn, "512700")["basis_kind"] == "source_full_repair"
    assert adjust_repo.rebuild_since(conn) == "2026-11-27"

    before = {d: dict(r) for d, r in rows.items()}
    again = repair_qfq.repair_code(conn, "512700", source_qfq, source_raw)
    after = {
        row["date"]: dict(row)
        for row in conn.execute("SELECT * FROM etf_daily WHERE code='512700' ORDER BY date")
    }
    assert again["status"] == "skipped"
    assert after == before
