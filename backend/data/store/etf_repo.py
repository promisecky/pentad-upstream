"""etfs 清单表 CRUD 与数据覆盖统计。"""

from __future__ import annotations

from datetime import datetime

from data.store.database import get_conn


def upsert_list(rows: list[dict]) -> int:
    """全量清单快照 upsert(不清空未出现在快照中的老标的); 返回新增数量。"""
    conn = get_conn()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    before = {r["code"] for r in conn.execute("SELECT code FROM etfs")}
    with conn:
        conn.executemany(
            """
            INSERT INTO etfs (code, name, fund_type, list_date, track_index, updated_at)
            VALUES (:code, :name, :fund_type, :list_date, :track_index, :updated_at)
            ON CONFLICT(code) DO UPDATE SET
                name=excluded.name,
                fund_type=COALESCE(excluded.fund_type, etfs.fund_type),
                updated_at=excluded.updated_at
            """,
            [
                {
                    "code": r["code"],
                    "name": r.get("name") or "",
                    "fund_type": r.get("fund_type"),
                    "list_date": r.get("list_date"),
                    "track_index": r.get("track_index"),
                    "updated_at": now,
                }
                for r in rows
            ],
        )
    after = {r["code"] for r in conn.execute("SELECT code FROM etfs")}
    return len(after - before)


def all_codes() -> list[str]:
    return [r["code"] for r in get_conn().execute("SELECT code FROM etfs ORDER BY code")]


def backfill_list_dates() -> int:
    """用首根K线日期回填/纠正 etfs.list_date; 返回更新条数。

    数据已回填至上市首日, 首根K线是上市日的可靠近似; 仅当源头缺该标的首段历史时偏晚。
    """
    with get_conn() as conn:
        cur = conn.execute(
            """
            UPDATE etfs SET list_date = (SELECT MIN(date) FROM etf_daily d WHERE d.code = etfs.code)
            WHERE EXISTS (SELECT 1 FROM etf_daily d WHERE d.code = etfs.code)
              AND (list_date IS NULL
                   OR list_date > (SELECT MIN(date) FROM etf_daily d WHERE d.code = etfs.code))
            """
        )
        return cur.rowcount


def list_with_coverage() -> list[dict]:
    """清单 + 每只标的 K线/份额覆盖区间(供数据管理页)。"""
    conn = get_conn()
    return [
        {
            "code": row["code"],
            "name": row["name"],
            "fund_type": row["fund_type"],
            "daily_first": row["df"],
            "daily_last": row["dl"],
            "daily_rows": row["dn"],
            "shares_last": row["sl"],
            "shares_rows": row["sn"],
        }
        for row in conn.execute(
            """
            SELECT e.code, e.name, e.fund_type,
                (SELECT MIN(date) FROM etf_daily d WHERE d.code = e.code) AS df,
                (SELECT MAX(date) FROM etf_daily d WHERE d.code = e.code) AS dl,
                (SELECT COUNT(*) FROM etf_daily d WHERE d.code = e.code) AS dn,
                (SELECT MAX(date) FROM etf_shares s WHERE s.code = e.code) AS sl,
                (SELECT COUNT(*) FROM etf_shares s WHERE s.code = e.code) AS sn
            FROM etfs e ORDER BY e.code
            """
        )
    ]
