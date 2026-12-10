"""事件应用: 只改除权日前 qfq OHLC, 幂等, 版本号与待重算日期。"""

from __future__ import annotations

import pytest

from domains.marketdata import adjustments as pure
from domains.marketdata.repositories import adjustments as repo
from domains.shared.db import get_conn


def _seed(conn) -> None:
    with conn:
        conn.executemany(
            "INSERT INTO etf_daily (date, code, open, close, high, low, volume, raw_close) "
            "VALUES (?, '512700', ?, ?, ?, ?, 100.0, ?)",
            [
                ("2026-11-27", 1.638, 1.638, 1.638, 1.638, 1.638),
                ("2026-11-30", 1.617, 1.617, 1.617, 1.617, 1.617),
                ("2026-12-01", 1.574, 1.574, 1.574, 1.574, 1.574),
            ],
        )


def test_apply_event_updates_qfq_only() -> None:
    conn = get_conn()
    _seed(conn)
    repo.upsert_state(conn, "512700", "source_full_repair", "v1")
    event = pure.InferredEvent(
        ex_date="2026-12-01",
        factor=1.0,
        offset=-0.05,
        kind="cash_dividend",
        pre_samples=2,
        post_samples=2,
        residual=0.0,
    )

    with conn:
        updated = repo.apply_event(conn, "512700", event)

    rows = {
        row["date"]: dict(row)
        for row in conn.execute("SELECT * FROM etf_daily WHERE code='512700' ORDER BY date")
    }
    assert updated == 2
    assert abs(rows["2026-11-27"]["close"] - 1.588) < 1e-9
    assert abs(rows["2026-11-30"]["close"] - 1.567) < 1e-9
    assert rows["2026-12-01"]["close"] == 1.574
    assert rows["2026-11-30"]["raw_close"] == 1.617
    assert rows["2026-11-30"]["volume"] == 100.0
    assert repo.qfq_revision(conn)
    assert repo.rebuild_since(conn) == "2026-12-01"

    with conn:
        assert repo.apply_event(conn, "512700", event) == 0
    assert conn.execute("SELECT close FROM etf_daily WHERE code='512700' AND date='2026-11-30'").fetchone()[0] == 1.567


def test_apply_event_requires_trusted_basis() -> None:
    conn = get_conn()
    _seed(conn)
    event = pure.InferredEvent(
        ex_date="2026-12-01",
        factor=1.0,
        offset=-0.05,
        kind="cash_dividend",
        pre_samples=2,
        post_samples=2,
        residual=0.0,
    )

    with pytest.raises(ValueError), conn:
        repo.apply_event(conn, "512700", event)


def test_revision_and_rebuild_since_helpers() -> None:
    conn = get_conn()
    first = repo.bump_qfq_revision(conn)
    second = repo.bump_qfq_revision(conn)
    assert first and second and first != second

    repo.set_rebuild_since(conn, "2026-12-01")
    repo.set_rebuild_since(conn, "2026-11-27")
    assert repo.rebuild_since(conn) == "2026-11-27"
    repo.clear_rebuild_since(conn)
    assert repo.rebuild_since(conn) is None
