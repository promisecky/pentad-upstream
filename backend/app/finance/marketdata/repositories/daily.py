"""etf_daily 日K表写入与覆盖查询。"""

from __future__ import annotations

from typing import Any

from app.core.db import get_conn

_UPSERT_SQL = """
INSERT INTO etf_daily (date, code, open, close, high, low, volume, raw_close)
VALUES (:date, :code, :open, :close, :high, :low, :volume, :raw_close)
ON CONFLICT(date, code) DO UPDATE SET
    open=COALESCE(excluded.open, open),
    close=COALESCE(excluded.close, close),
    high=COALESCE(excluded.high, high),
    low=COALESCE(excluded.low, low),
    volume=COALESCE(excluded.volume, volume),
    raw_close=COALESCE(excluded.raw_close, raw_close)
"""


def upsert_rows(code: str, rows: list[dict]) -> int:
    """写入某日K序列(边拉边写场景逐批调用); 返回写入条数。"""
    if not rows:
        return 0
    conn = get_conn()
    with conn:
        conn.executemany(
            _UPSERT_SQL,
            [
                {
                    "date": r["date"],
                    "code": code,
                    "open": r.get("open"),
                    "close": r.get("close"),
                    "high": r.get("high"),
                    "low": r.get("low"),
                    "volume": r.get("volume"),
                    "raw_close": r.get("raw_close"),
                }
                for r in rows
            ],
        )
    return len(rows)


def coverage(code: str) -> dict[str, Any]:
    row = (
        get_conn()
        .execute(
            "SELECT MIN(date) AS first_date, MAX(date) AS last_date, COUNT(*) AS n FROM etf_daily WHERE code=?",
            (code,),
        )
        .fetchone()
    )
    return {"first_date": row["first_date"], "last_date": row["last_date"], "rows": row["n"]}


def history(code: str, limit: int = 800) -> list[dict]:
    """按日期升序返回最近 limit 根(默认 800, 覆盖腾讯单次区间上限)。"""
    rows = (
        get_conn()
        .execute(
            "SELECT date, open, close, high, low, volume, raw_close FROM etf_daily "
            "WHERE code=? ORDER BY date DESC LIMIT ?",
            (code, limit),
        )
        .fetchall()
    )
    return [dict(r) for r in reversed(rows)]


def history_until(code: str, end: str, limit: int = 120) -> list[dict]:
    """截止 end 的最近 limit 根(时点回放用, 绝不返回 end 之后的行)。"""
    rows = (
        get_conn()
        .execute(
            "SELECT date, open, close, high, low, volume, raw_close FROM etf_daily "
            "WHERE code=? AND date<=? ORDER BY date DESC LIMIT ?",
            (code, end, limit),
        )
        .fetchall()
    )
    return [dict(r) for r in reversed(rows)]


def window(code: str, start: str, end: str) -> list[dict]:
    """指定日期区间的已存 K 线，供复权重叠审计对比。"""
    return [
        dict(r)
        for r in get_conn().execute(
            "SELECT date, open, close, high, low, volume, raw_close FROM etf_daily "
            "WHERE code=? AND date BETWEEN ? AND ? ORDER BY date",
            (code, start, end),
        )
    ]


def latest_per_code() -> dict[str, str]:
    """全部标的的最新 K 线日期 {code: date}, 回填增量判断用。"""
    return {
        r["code"]: r["last_date"]
        for r in get_conn().execute("SELECT code, MAX(date) AS last_date FROM etf_daily GROUP BY code")
        if r["last_date"]
    }


def stats_per_code() -> dict[str, tuple[str, str, int]]:
    """{code: (最早日期, 最新日期, 行数)}; 最早日期用于识别被旧回填下限截断的标的。"""
    return {
        r["code"]: (r["first_date"], r["last_date"], r["n"])
        for r in get_conn().execute(
            "SELECT code, MIN(date) AS first_date, MAX(date) AS last_date, COUNT(*) AS n FROM etf_daily GROUP BY code"
        )
    }


def update_raw_closes(code: str, values: dict[str, float]) -> int:
    """把未复权收盘按日期写回；只补缺失/更新 raw_close，不动 qfq 列。"""
    if not values:
        return 0
    conn = get_conn()
    with conn:
        conn.executemany(
            "UPDATE etf_daily SET raw_close=? WHERE code=? AND date=?",
            [(float(close), code, day) for day, close in values.items()],
        )
    return len(values)

