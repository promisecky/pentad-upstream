"""etf_shares 份额表写入、查询与份额跳变甄别结果(etf_share_scale)读写。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from data.store.database import get_conn


def upsert_day(date: str, shares_by_code: dict[str, float], known_codes: set[str]) -> int:
    """写入某日份额快照(仅落在册标的); 返回写入条数。"""
    rows = [{"date": date, "code": c, "shares_yi": v} for c, v in shares_by_code.items() if c in known_codes]
    if not rows:
        return 0
    with get_conn() as conn:
        conn.executemany(
            """
            INSERT INTO etf_shares (date, code, shares_yi) VALUES (:date, :code, :shares_yi)
            ON CONFLICT(date, code) DO UPDATE SET shares_yi=excluded.shares_yi
            """,
            rows,
        )
    return len(rows)


def existing_dates() -> set[str]:
    return {r["date"] for r in get_conn().execute("SELECT DISTINCT date FROM etf_shares")}


def history(code: str, limit: int = 2000) -> list[dict]:
    """按日期升序返回最近 limit 条份额(默认 2000, 覆盖 8 年交易日)。"""
    rows = (
        get_conn()
        .execute(
            "SELECT date, shares_yi FROM etf_shares WHERE code=? ORDER BY date DESC LIMIT ?",
            (code, limit),
        )
        .fetchall()
    )
    return [dict(r) for r in reversed(rows)]


def history_until(code: str, end: str, limit: int = 60) -> list[dict]:
    """截止 end 的最近 limit 条份额(份额 T+1 发布, 调用方先按发布日退一天)。"""
    rows = (
        get_conn()
        .execute(
            "SELECT date, shares_yi FROM etf_shares WHERE code=? AND date<=? ORDER BY date DESC LIMIT ?",
            (code, end, limit),
        )
        .fetchall()
    )
    return [dict(r) for r in reversed(rows)]


def latest_per_code() -> dict[str, str]:
    return {
        r["code"]: r["last_date"]
        for r in get_conn().execute("SELECT code, MAX(date) AS last_date FROM etf_shares GROUP BY code")
        if r["last_date"]
    }


JUMP_SCAN_RATIO = 1.3  # 单日份额倍率超出 1/1.3~1.3 才送甄别(更小的变化是正常申赎)


def jump_candidates(min_ratio: float = JUMP_SCAN_RATIO) -> list[dict[str, Any]]:
    """单日份额倍率超出 [1/min_ratio, min_ratio] 的跳变(含比值), 按代码/日期升序。"""
    rows = get_conn().execute(
        """
        SELECT code, date, shares_yi / prev AS ratio FROM (
            SELECT code, date, shares_yi, LAG(shares_yi) OVER (PARTITION BY code ORDER BY date) AS prev
            FROM etf_shares
        )
        WHERE prev > 0 AND shares_yi > 0 AND (shares_yi / prev >= ? OR shares_yi / prev <= ?)
        ORDER BY code, date
        """,
        (min_ratio, 1 / min_ratio),
    )
    return [dict(r) for r in rows]


def scale_events(code: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
    """已甄别的份额跳变; 不传 code 返回全部(code 用于批量归一)。"""
    sql = "SELECT code, date, ratio, method FROM etf_share_scale WHERE date <= ?"
    params: list[Any] = [end or "9999-12-31"]
    if code:
        sql += " AND code = ?"
        params.append(code)
    return [dict(r) for r in get_conn().execute(sql + " ORDER BY code, date", params)]


def upsert_scales(events: list[dict[str, Any]]) -> int:
    """写入甄别结果(幂等覆盖): events 每项含 code/date/ratio/method。"""
    if not events:
        return 0
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_conn() as conn:
        conn.executemany(
            """
            INSERT INTO etf_share_scale (code, date, ratio, method, detected_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(code, date) DO UPDATE SET
                ratio=excluded.ratio, method=excluded.method, detected_at=excluded.detected_at
            """,
            [(e["code"], e["date"], e["ratio"], e["method"], stamp) for e in events],
        )
    return len(events)
