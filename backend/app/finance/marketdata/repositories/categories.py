"""ETF 分类与分类规则的读写、首次播种与待标记清单读模型。"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

from app.core.db import get_conn
from app.finance.marketdata.categories import (
    CATEGORIES,
    CATEGORY_VALUES,
    DEFAULT_CATEGORY,
    INDUSTRY_THEME,
    classify_etf,
    default_rules,
)

BOOTSTRAP_KEY = "etf_category_bootstrapped_at"
CATEGORY_REVISION_KEY = "etf_category_revision"
SOURCE_LABELS = {
    "bootstrap": "初始化",
    "rule": "规则",
    "manual": "人工确认",
}
VALID_SOURCES = tuple(SOURCE_LABELS)
RULE_FIELDS = ("name", "fund_type")
RULE_MATCH_TYPES = ("contains", "equals")


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _meta_get(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM app_meta WHERE key=?", (key,)).fetchone()
    return str(row[0]) if row else None


def _meta_set(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO app_meta (key, value, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
        (key, value, _now()),
    )


def _bump_revision(conn: sqlite3.Connection) -> None:
    _meta_set(conn, CATEGORY_REVISION_KEY, str(time.time_ns()))


def category_revision(conn: sqlite3.Connection) -> str:
    try:
        return _meta_get(conn, CATEGORY_REVISION_KEY) or ""
    except sqlite3.Error:
        return ""


def load_rules(conn: sqlite3.Connection | None = None) -> list[dict[str, Any]]:
    conn = conn or get_conn()
    rows = conn.execute(
        "SELECT id, priority, field, match_type, pattern, category, enabled, note, "
        "created_at, updated_at FROM etf_category_rule ORDER BY priority, id"
    ).fetchall()
    return [
        {
            "id": int(row[0]),
            "priority": int(row[1]),
            "field": str(row[2]),
            "match_type": str(row[3]),
            "pattern": str(row[4]),
            "category": str(row[5]),
            "enabled": bool(row[6]),
            "note": row[7],
            "created_at": row[8],
            "updated_at": row[9],
        }
        for row in rows
    ]


def _seed_default_rules(conn: sqlite3.Connection) -> int:
    existing = conn.execute("SELECT COUNT(*) FROM etf_category_rule").fetchone()[0]
    if int(existing) > 0:
        return 0
    now = _now()
    rows = [
        (
            rule["priority"],
            rule["field"],
            rule["match_type"],
            rule["pattern"],
            rule["category"],
            1 if rule["enabled"] else 0,
            rule["note"],
            now,
            now,
        )
        for rule in default_rules()
    ]
    with conn:
        conn.executemany(
            "INSERT INTO etf_category_rule "
            "(priority, field, match_type, pattern, category, enabled, note, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
    return len(rows)


def bootstrap_if_needed(conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """首次部署播种默认规则并把存量 ETF 固化为已确认分类；之后只读等待人工标记。

    空库不会写入完成标记，避免种子恢复/首次同步后存量 ETF 全部变成待标记。
    """
    own = conn is None
    conn = conn or get_conn()
    rules_added = _seed_default_rules(conn)
    marker = _meta_get(conn, BOOTSTRAP_KEY)
    if marker is not None:
        return {"rules_added": rules_added, "bootstrapped": 0, "already": True}
    etfs = conn.execute("SELECT code, name, fund_type FROM etfs").fetchall()
    if not etfs:
        return {"rules_added": rules_added, "bootstrapped": 0, "already": False}
    rules = load_rules(conn)
    now = _now()
    labels: list[tuple[str, str, str, str]] = []
    for code, name, fund_type in etfs:
        category, _ = classify_etf(
            str(fund_type) if fund_type is not None else None,
            str(name) if name is not None else None,
            rules,
        )
        labels.append((str(code), category, "bootstrap", now))
    with conn:
        conn.executemany(
            "INSERT OR IGNORE INTO etf_category "
            "(code, category, source, note, confirmed_at, updated_at) "
            "VALUES (?, ?, ?, NULL, ?, ?)",
            [(code, category, source, stamp, stamp) for code, category, source, stamp in labels],
        )
        _meta_set(conn, BOOTSTRAP_KEY, now)
        _bump_revision(conn)
    if own:
        conn.close()
    return {"rules_added": rules_added, "bootstrapped": len(labels), "already": False}


def _effective_category(row: Mapping[str, Any]) -> str:
    return str(row.get("category") or row.get("suggested_category") or DEFAULT_CATEGORY)


def summary(conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    conn = conn or get_conn()
    total_row = conn.execute(
        "SELECT COUNT(*), SUM(CASE WHEN status='active' THEN 1 ELSE 0 END), "
        "SUM(CASE WHEN status='delisted' THEN 1 ELSE 0 END) FROM etfs"
    ).fetchone()
    total = int(total_row[0] or 0)
    active = int(total_row[1] or 0)
    delisted = int(total_row[2] or 0)
    confirmed = int(conn.execute("SELECT COUNT(*) FROM etf_category").fetchone()[0])
    unmarked_row = conn.execute(
        "SELECT COUNT(*), "
        "SUM(CASE WHEN e.status='active' THEN 1 ELSE 0 END) "
        "FROM etfs e LEFT JOIN etf_category c ON c.code=e.code WHERE c.code IS NULL"
    ).fetchone()
    unmarked = int(unmarked_row[0] or 0)
    unmarked_active = int(unmarked_row[1] or 0)
    category_counts = {value: 0 for value in CATEGORY_VALUES}
    for category, count in conn.execute(
        "SELECT category, COUNT(*) FROM etf_category GROUP BY category"
    ):
        category_counts[str(category)] = int(count)
    return {
        "total": total,
        "active": active,
        "delisted": delisted,
        "confirmed": confirmed,
        "unmarked": unmarked,
        "unmarked_active": unmarked_active,
        "category_counts": category_counts,
    }


def list_categories(
    state: str = "all",
    category: str | None = None,
    q: str | None = None,
    page: int = 1,
    page_size: int = 50,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """返回分类管理页数据：summary + 分类定义 + 规则 + 当前页行（含规则建议）。"""
    if state not in ("all", "unmarked", "confirmed"):
        raise ValueError("state 仅支持 all/unmarked/confirmed")
    if category is not None and category not in CATEGORY_VALUES:
        raise ValueError(f"未知分类: {category}")
    if page < 1:
        raise ValueError("page 必须大于等于 1")
    if page_size < 1 or page_size > 200:
        raise ValueError("page_size 需在 1-200 之间")
    conn = conn or get_conn()
    rules = load_rules(conn)
    rows: list[dict[str, Any]] = []
    for row in conn.execute(
        "SELECT e.code, e.name, e.fund_type, e.status, e.list_date, e.last_seen_at, "
        "e.delisted_at, c.category, c.source, c.note, c.confirmed_at, c.updated_at "
        "FROM etfs e LEFT JOIN etf_category c ON c.code=e.code ORDER BY e.code"
    ):
        code = str(row[0])
        name = str(row[1]) if row[1] is not None else ""
        fund_type = str(row[2]) if row[2] is not None else None
        category_value = str(row[7]) if row[7] is not None else None
        suggested, rule = classify_etf(fund_type, name, rules)
        item = {
            "code": code,
            "name": name,
            "fund_type": fund_type,
            "status": str(row[3]),
            "list_date": row[4],
            "last_seen_at": row[5],
            "delisted_at": row[6],
            "category": category_value,
            "category_label": None,
            "source": row[8],
            "source_label": SOURCE_LABELS.get(str(row[8]), str(row[8])) if row[8] else None,
            "note": row[9],
            "confirmed_at": row[10],
            "updated_at": row[11],
            "suggested_category": suggested,
            "suggested_rule_id": int(rule["id"]) if rule and rule.get("id") is not None else None,
            "suggested_pattern": str(rule.get("pattern")) if rule else None,
            "suggested_note": str(rule.get("note")) if rule and rule.get("note") else None,
        }
        effective = category_value or suggested
        if state == "unmarked" and category_value is not None:
            continue
        if state == "confirmed" and category_value is None:
            continue
        if category and effective != category:
            continue
        if q:
            needle = q.strip().lower()
            if needle and needle not in code.lower() and needle not in name.lower():
                continue
        rows.append(item)

    if state == "all":
        rows.sort(key=lambda item: 0 if item["category"] is None else 1)
    total = len(rows)
    start = (page - 1) * page_size
    page_rows = rows[start : start + page_size]
    categories = [dict(item) for item in CATEGORIES]
    for item in page_rows:
        if item["category"]:
            label = next(
                (entry["label"] for entry in categories if entry["value"] == item["category"]),
                item["category"],
            )
            item["category_label"] = label
    return {
        "summary": summary(conn),
        "categories": categories,
        "rules": rules,
        "rows": page_rows,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def save_categories(
    items: Iterable[Mapping[str, Any]],
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """人工确认/修改分类；分类改动递增 revision，主题乘数缓存随之下一次读取失效。"""
    conn = conn or get_conn()
    normalized: list[tuple[str, str, str, str | None, str, str]] = []
    now = _now()
    for item in items:
        code = str(item.get("code") or "").strip()
        category = str(item.get("category") or "").strip()
        source = str(item.get("source") or "manual")
        note = item.get("note")
        if not code:
            raise ValueError("code 不能为空")
        if category not in CATEGORY_VALUES:
            raise ValueError(f"{code}: 未知分类 {category}")
        if source not in VALID_SOURCES:
            raise ValueError(f"{code}: 未知来源 {source}")
        normalized.append(
            (code, category, source, str(note).strip() if note is not None else None, now, now)
        )
    if not normalized:
        return {"updated": 0}
    codes = {code for code, *_ in normalized}
    existing = {
        str(row[0])
        for row in conn.execute(
            f"SELECT code FROM etfs WHERE code IN ({','.join('?' for _ in codes)})",
            list(codes),
        )
    }
    missing = sorted(codes - existing)
    if missing:
        raise ValueError(f"未知 ETF 代码: {', '.join(missing[:10])}")
    with conn:
        conn.executemany(
            "INSERT INTO etf_category (code, category, source, note, confirmed_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(code) DO UPDATE SET "
            "category=excluded.category, source=excluded.source, note=excluded.note, "
            "confirmed_at=excluded.confirmed_at, updated_at=excluded.updated_at",
            normalized,
        )
        _bump_revision(conn)
    return {"updated": len(normalized)}


def save_rule(
    payload: Mapping[str, Any],
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    conn = conn or get_conn()
    field = str(payload.get("field") or "name")
    match_type = str(payload.get("match_type") or "contains")
    pattern = str(payload.get("pattern") or "").strip()
    category = str(payload.get("category") or "")
    priority = int(payload.get("priority") or 100)
    enabled = bool(payload.get("enabled", True))
    note = str(payload.get("note") or "").strip() or None
    if field not in RULE_FIELDS:
        raise ValueError(f"field 仅支持 {'/'.join(RULE_FIELDS)}")
    if match_type not in RULE_MATCH_TYPES:
        raise ValueError(f"match_type 仅支持 {'/'.join(RULE_MATCH_TYPES)}")
    if not pattern:
        raise ValueError("pattern 不能为空")
    if category not in CATEGORY_VALUES:
        raise ValueError(f"未知分类: {category}")
    now = _now()
    rule_id = payload.get("id")
    with conn:
        if rule_id is not None:
            cur = conn.execute(
                "UPDATE etf_category_rule SET priority=?, field=?, match_type=?, pattern=?, "
                "category=?, enabled=?, note=?, updated_at=? WHERE id=?",
                (priority, field, match_type, pattern, category, 1 if enabled else 0, note, now, int(rule_id)),
            )
            if cur.rowcount == 0:
                raise ValueError(f"规则不存在: {rule_id}")
            saved_id = int(rule_id)
        else:
            cur = conn.execute(
                "INSERT INTO etf_category_rule "
                "(priority, field, match_type, pattern, category, enabled, note, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (priority, field, match_type, pattern, category, 1 if enabled else 0, note, now, now),
            )
            saved_id = int(cur.lastrowid)
    return next(rule for rule in load_rules(conn) if rule["id"] == saved_id)


def delete_rule(rule_id: int, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    conn = conn or get_conn()
    with conn:
        cur = conn.execute("DELETE FROM etf_category_rule WHERE id=?", (int(rule_id),))
    if cur.rowcount == 0:
        raise ValueError(f"规则不存在: {rule_id}")
    return {"deleted": int(rule_id)}


def confirmed_codes(category: str, conn: sqlite3.Connection) -> list[str]:
    """只返回已确认分类的代码；etf_category 缺失或无记录均视为未标记。"""
    rows = conn.execute(
        "SELECT code FROM etf_category WHERE category=? ORDER BY code",
        (category,),
    ).fetchall()
    return [str(row[0]) for row in rows]


def category_labels() -> dict[str, str]:
    return {item["value"]: item["label"] for item in CATEGORIES}


def industry_theme_codes(conn: sqlite3.Connection) -> list[str]:
    return confirmed_codes(INDUSTRY_THEME, conn)
