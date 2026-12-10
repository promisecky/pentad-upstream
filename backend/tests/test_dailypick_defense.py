"""/api/dailypick/defense: 防御排名行附带前一交易日的排名对比基准。"""

from __future__ import annotations

import pytest

from domains.shared.db import get_conn
from pages.strategy.today import dailypick


def test_defense_preview_attaches_prev_rank(monkeypatch: pytest.MonkeyPatch) -> None:
    conn = get_conn()
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO trade_calendar (date) VALUES (?)",
            [("2026-12-09",), ("2026-12-10",)],
        )
    payload = {
        "as_of": "2026-12-10",
        "ranking": [
            {"code": "515450", "rank": 1},
            {"code": "562320", "rank": 2},
            {"code": "159798", "rank": 3},
        ],
    }
    prev_payload = {
        "as_of": "2026-12-09",
        "ranking": [
            {"code": "515450", "rank": 3},
            {"code": "562320", "rank": 1},
        ],
    }
    calls: list[tuple[str, dict[str, object]]] = []

    monkeypatch.setattr(dailypick.defense, "build_cached", lambda _conn: payload)

    def fake_build_at_cached(_conn: object, date: str, **kwargs: object) -> dict[str, object]:
        calls.append((date, kwargs))
        return prev_payload

    monkeypatch.setattr(dailypick.defense, "build_at_cached", fake_build_at_cached)

    data = dailypick.defense_preview()

    assert data["prev_rank_available"] is True
    assert {row["code"]: row["prev_rank"] for row in data["ranking"]} == {
        "515450": 3,
        "562320": 1,
        "159798": None,
    }
    assert calls == [("2026-12-09", {"with_ma60": True})]
    # 只装饰返回副本，不污染 build_cached 的进程内缓存。
    assert "prev_rank" not in payload["ranking"][0]
