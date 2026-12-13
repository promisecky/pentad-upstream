"""etfs 清单表 CRUD、生命周期状态与数据覆盖统计。"""

from __future__ import annotations

from datetime import datetime, timedelta

from app.core.db import get_conn

ETF_DELIST_GRACE_DAYS = 14  # 连续缺席成功清单快照的宽限期，避免临时停牌/抓取缺失误判
ETF_LIST_MIN_CODES = 100  # 过于残缺的清单不参与退市判定


def upsert_list(rows: list[dict], seen_at: str | None = None) -> int:
    """全量清单快照 upsert；返回新增数量。

    出现在清单中的标的置为在册并刷新 last_seen_at；消失在清单中的不在本次删除，
    由 mark_missing 在宽限期后标记退市，保留历史数据以便回测。
    """
    conn = get_conn()
    now = seen_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    before = {r["code"] for r in conn.execute("SELECT code FROM etfs")}
    with conn:
        conn.executemany(
            """
            INSERT INTO etfs
                (code, name, fund_type, list_date, track_index, status, last_seen_at, delisted_at, updated_at)
            VALUES
                (:code, :name, :fund_type, :list_date, :track_index, 'active', :now, NULL, :now)
            ON CONFLICT(code) DO UPDATE SET
                name=excluded.name,
                fund_type=COALESCE(excluded.fund_type, etfs.fund_type),
                status='active',
                last_seen_at=excluded.last_seen_at,
                delisted_at=NULL,
                updated_at=excluded.updated_at
            """,
            [
                {
                    "code": r["code"],
                    "name": r.get("name") or "",
                    "fund_type": r.get("fund_type"),
                    "list_date": r.get("list_date"),
                    "track_index": r.get("track_index"),
                    "now": now,
                }
                for r in rows
            ],
        )
    after = {r["code"] for r in conn.execute("SELECT code FROM etfs")}
    return len(after - before)


def mark_missing(
    seen_codes: set[str],
    now: str | None = None,
    grace_days: int = ETF_DELIST_GRACE_DAYS,
    min_codes: int = ETF_LIST_MIN_CODES,
) -> int:
    """把连续缺席成功清单的标的标记退市；返回本次新标记数量。

    只处理已经有过成功清单记录（last_seen_at 非空）的标的，避免旧库首次接入时
    把历史代码一次性误判；过于残缺的清单直接跳过。
    """
    if len(seen_codes) < min_codes:
        return 0
    conn = get_conn()
    stamp = now or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cutoff = (datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S") - timedelta(days=grace_days)).strftime(
        "%Y-%m-%d %H:%M:%S"
    )
    stale = [
        str(row["code"])
        for row in conn.execute(
            "SELECT code FROM etfs WHERE status='active' AND last_seen_at IS NOT NULL AND last_seen_at < ?",
            (cutoff,),
        )
    ]
    missing = [code for code in stale if code not in seen_codes]
    if not missing:
        return 0
    with conn:
        conn.executemany(
            "UPDATE etfs SET status='delisted', delisted_at=?, updated_at=? WHERE code=? AND status='active'",
            [(stamp, stamp, code) for code in missing],
        )
    return len(missing)


def active_codes() -> list[str]:
    return [
        r["code"]
        for r in get_conn().execute("SELECT code FROM etfs WHERE status='active' ORDER BY code")
    ]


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
            "status": row["status"],
            "last_seen_at": row["last_seen_at"],
            "delisted_at": row["delisted_at"],
            "daily_first": row["df"],
            "daily_last": row["dl"],
            "daily_rows": row["dn"],
            "shares_last": row["sl"],
            "shares_rows": row["sn"],
        }
        for row in conn.execute(
            """
            SELECT e.code, e.name, e.fund_type, e.status, e.last_seen_at, e.delisted_at,
                (SELECT MIN(date) FROM etf_daily d WHERE d.code = e.code) AS df,
                (SELECT MAX(date) FROM etf_daily d WHERE d.code = e.code) AS dl,
                (SELECT COUNT(*) FROM etf_daily d WHERE d.code = e.code) AS dn,
                (SELECT MAX(date) FROM etf_shares s WHERE s.code = e.code) AS sl,
                (SELECT COUNT(*) FROM etf_shares s WHERE s.code = e.code) AS sn
            FROM etfs e ORDER BY e.code
            """
        )
    ]


def active_missing_bar(day: str) -> list[str]:
    """当日还没有任何 K 线的在册标的。"""
    rows = get_conn().execute(
        "SELECT e.code FROM etfs e WHERE e.status='active' AND NOT EXISTS ("
        " SELECT 1 FROM etf_daily d WHERE d.code=e.code AND d.date=?"
        ") ORDER BY e.code",
        (day,),
    ).fetchall()
    return [str(row["code"]) for row in rows]
