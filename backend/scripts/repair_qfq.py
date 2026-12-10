"""ETF qfq 全历史审计/修复（本地/shadow only）。

前复权是移动序列: 分红/折算后, 数据源会把除权日前全部历史重算。增量抓取只补
最新日期, 所以本地/生产可能停留在旧基准, 或只复权了一根。本脚本用数据源当前的
qfq 全历史覆盖本地 qfq OHLC, 把公司行为事件写入 etf_adjust_event, 并把该 code
标记为可信基准; 不插入生产没有的 bar (除非 --insert-missing)。

用法:
    ../.venv/bin/python scripts/repair_qfq.py audit --db /tmp/pentad-shadow/home/dailyscope.db \
        --scope active --limit 20 --report /tmp/qfq-audit.json
    ../.venv/bin/python scripts/repair_qfq.py repair --db ... --scope scoring --yes
    ../.venv/bin/python scripts/repair_qfq.py verify --db ...
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from domains.marketdata import adjustments as pure
from domains.marketdata.repositories import adjustments as adjust_repo
from domains.marketdata.sources import kline
from domains.shared.config import KLINE_START_DATE

ABS_TOL = 0.002
REL_TOL = 0.0005


def _connect(db: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=10000")
    adjust_repo.ensure_schema(conn)
    return conn


def _codes(conn: sqlite3.Connection, scope: str, codes: Sequence[str] | None, limit: int | None) -> list[str]:
    if codes:
        return list(codes)
    if scope == "all":
        sql = "SELECT code FROM etfs ORDER BY code"
    elif scope == "scoring":
        sql = (
            "SELECT code FROM etfs WHERE status='active' AND fund_type='指数型-股票' "
            "AND name NOT LIKE '%港股%' AND name NOT LIKE '%恒生%' AND name NOT LIKE '%恒指%' "
            "AND name NOT LIKE '%香港%' AND name NOT LIKE '%H股%' AND name NOT LIKE '%沪港深%' "
            "AND name NOT LIKE '%AH%' ORDER BY code"
        )
    else:
        sql = "SELECT code FROM etfs WHERE status='active' ORDER BY code"
    result = [str(row["code"]) for row in conn.execute(sql)]
    return result[:limit] if limit else result


def _stored(conn: sqlite3.Connection, code: str) -> dict[str, dict[str, Any]]:
    return {
        str(row["date"]): dict(row)
        for row in conn.execute(
            "SELECT date, open, close, high, low, volume, raw_close FROM etf_daily "
            "WHERE code=? ORDER BY date",
            (code,),
        )
    }


def _source(code: str, start: str, end: str) -> tuple[list[dict], list[dict]]:
    qfq = kline.fetch_kline(code, start_date=start, end_date=end, fq="qfq")
    raw = kline.fetch_kline(code, start_date=start, end_date=end, fq="")
    return list(qfq), list(raw)


def _valid_source(bars: Iterable[dict]) -> tuple[list[dict], int]:
    valid: list[dict] = []
    dropped = 0
    for bar in bars:
        try:
            o, c, h, low = (float(bar[k]) for k in ("open", "close", "high", "low"))
        except (KeyError, TypeError, ValueError):
            dropped += 1
            continue
        if min(o, c, h, low) <= 0 or h < max(o, c) or low > min(o, c):
            dropped += 1
            continue
        valid.append(bar)
    return valid, dropped


def _differs(stored: dict[str, Any], source: dict[str, Any]) -> bool:
    for key in ("open", "close", "high", "low"):
        old = stored.get(key)
        new = source.get(key)
        if new is None:
            continue
        if old is None:
            return True
        if abs(float(old) - float(new)) > max(ABS_TOL, REL_TOL * abs(float(new))):
            return True
    return False


def repair_code(
    conn: sqlite3.Connection,
    code: str,
    source_qfq: list[dict],
    source_raw: list[dict],
    *,
    insert_missing: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """用源 qfq 覆盖本地 qfq OHLC; 返回统计。调用方负责事务/网络。"""
    state = adjust_repo.get_state(conn, code)
    if not force and state and state.get("basis_kind") == "source_full_repair":
        return {"code": code, "status": "skipped", "updated": 0, "events": 0}
    source, dropped = _valid_source(source_qfq)
    source_by = {str(bar["date"]): bar for bar in source}
    if not source_by:
        return {"code": code, "status": "no_source", "updated": 0, "events": 0, "dropped": dropped}
    stored = _stored(conn, code)
    raw_by = {
        str(bar["date"]): float(bar["close"])
        for bar in source_raw
        if bar.get("close") is not None
    }
    qfq_by = {str(bar["date"]): float(bar["close"]) for bar in source if bar.get("close") is not None}
    events: list[pure.InferredEvent] = pure.derive_events_from_raw_qfq(raw_by, qfq_by)
    if not events:
        inferred = pure.infer_overlap_event(source, list(stored.values()))
        if inferred is not None:
            events = [inferred]

    first_changed: str | None = None
    updated = 0
    with conn:
        revision = adjust_repo.bump_qfq_revision(conn)
        for date in sorted(source_by):
            bar = source_by[date]
            old = stored.get(date)
            if old is None and not insert_missing:
                continue
            raw_value = raw_by.get(date)
            qfq_diff = old is None or _differs(old, bar)
            raw_diff = raw_value is not None and (old is None or old.get("raw_close") != raw_value)
            if not qfq_diff and not raw_diff:
                continue
            if qfq_diff and first_changed is None:
                first_changed = date
            if old is None:
                conn.execute(
                    "INSERT OR REPLACE INTO etf_daily "
                    "(date, code, open, close, high, low, volume, raw_close) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        date,
                        code,
                        bar.get("open"),
                        bar.get("close"),
                        bar.get("high"),
                        bar.get("low"),
                        bar.get("volume"),
                        raw_by.get(date),
                    ),
                )
            else:
                conn.execute(
                    "UPDATE etf_daily SET "
                    "open=COALESCE(?, open), close=COALESCE(?, close), "
                    "high=COALESCE(?, high), low=COALESCE(?, low), "
                    "raw_close=COALESCE(?, raw_close) "
                    "WHERE code=? AND date=?",
                    (
                        bar.get("open"),
                        bar.get("close"),
                        bar.get("high"),
                        bar.get("low"),
                        raw_by.get(date),
                        code,
                        date,
                    ),
                )
            updated += 1
        for event in events:
            adjust_repo.upsert_event(
                conn,
                code,
                event,
                source="full_repair",
                applied=True,
                basis_version=revision,
                evidence={
                    "pre_samples": event.pre_samples,
                    "post_samples": event.post_samples,
                    "residual": event.residual,
                },
            )
        adjust_repo.upsert_state(
            conn,
            code,
            "source_full_repair",
            revision,
            last_audit_end=max(source_by) if source_by else None,
            note=f"repair_qfq updated={updated} events={len(events)}",
        )
        rebuild = min(
            [date for date in (first_changed, *(event.ex_date for event in events)) if date],
            default=None,
        )
        if rebuild:
            adjust_repo.set_rebuild_since(conn, rebuild)
    return {
        "code": code,
        "status": "repaired",
        "updated": updated,
        "events": len(events),
        "dropped": dropped,
        "first_changed": first_changed,
        "rebuild_since": rebuild,
    }


def audit_code(conn: sqlite3.Connection, code: str, source_qfq: list[dict], source_raw: list[dict]) -> dict[str, Any]:
    source, dropped = _valid_source(source_qfq)
    if not source:
        return {"code": code, "status": "no_source", "dropped": dropped}
    stored = _stored(conn, code)
    source_by = {str(bar["date"]): bar for bar in source}
    common = sorted(set(stored) & set(source_by))
    mismatched = [date for date in common if _differs(stored[date], source_by[date])]
    raw_by = {str(bar["date"]): float(bar["close"]) for bar in source_raw if bar.get("close") is not None}
    qfq_by = {str(bar["date"]): float(bar["close"]) for bar in source if bar.get("close") is not None}
    events = pure.derive_events_from_raw_qfq(raw_by, qfq_by)
    inferred = pure.infer_overlap_event(source, list(stored.values())) if not events else None
    if inferred is not None:
        events = [inferred]
    return {
        "code": code,
        "status": "diff" if mismatched else "same",
        "stored": len(stored),
        "source": len(source),
        "common": len(common),
        "mismatched": len(mismatched),
        "first_mismatch": mismatched[0] if mismatched else None,
        "dropped": dropped,
        "raw_missing": max(0, len(source) - len(raw_by)),
        "events": [
            {
                "ex_date": event.ex_date,
                "kind": event.kind,
                "factor": round(event.factor, 6),
                "offset": round(event.offset, 6),
                "pre": event.pre_samples,
                "post": event.post_samples,
                "residual": round(event.residual, 6),
            }
            for event in events
        ],
    }


def _run(args: argparse.Namespace, repair: bool) -> int:
    conn = _connect(args.db)
    try:
        codes = _codes(conn, args.scope, args.codes, args.limit)
        if repair and not args.yes:
            raise SystemExit("refusing to write qfq without --yes")
        results: list[dict[str, Any]] = []
        for i, code in enumerate(codes, 1):
            try:
                source_qfq, source_raw = _source(code, args.start, args.end)
                if repair:
                    result = repair_code(
                        conn,
                        code,
                        source_qfq,
                        source_raw,
                        insert_missing=args.insert_missing,
                        force=args.force,
                    )
                else:
                    result = audit_code(conn, code, source_qfq, source_raw)
            except Exception as exc:  # noqa: BLE001 - 单只失败不终止批次
                result = {"code": code, "status": "error", "error": f"{type(exc).__name__}: {exc}"}
            results.append(result)
            if i % 10 == 0 or i == len(codes):
                print(f"[{i}/{len(codes)}] {code}: {result.get('status')} {result}", flush=True)
        if args.report:
            Path(args.report).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"report -> {args.report}")
        diff = sum(1 for r in results if r.get("status") == "diff")
        repaired = sum(1 for r in results if r.get("status") == "repaired")
        errors = sum(1 for r in results if r.get("status") == "error")
        print(f"summary: codes={len(results)} diff={diff} repaired={repaired} errors={errors}")
        return 1 if errors else 0
    finally:
        conn.close()


def _verify(conn: sqlite3.Connection) -> int:
    checks: dict[str, Any] = {}
    row = conn.execute(
        "SELECT date, close, raw_close FROM etf_daily WHERE code='512700' "
        "AND date IN ('2026-11-27','2026-11-30','2026-12-01') ORDER BY date"
    ).fetchall()
    checks["512700"] = [dict(r) for r in row]
    checks["negative_prices"] = conn.execute(
        "SELECT COUNT(*) FROM etf_daily WHERE close <= 0 OR open <= 0 OR high <= 0 OR low <= 0"
    ).fetchone()[0]
    checks["pending_events"] = conn.execute(
        "SELECT COUNT(*) FROM etf_adjust_event WHERE applied_at IS NULL"
    ).fetchone()[0]
    checks["repaired_codes"] = conn.execute(
        "SELECT COUNT(*) FROM etf_adjust_state WHERE basis_kind='source_full_repair'"
    ).fetchone()[0]
    checks["qfq_revision"] = adjust_repo.qfq_revision(conn)
    print(json.dumps(checks, ensure_ascii=False, indent=2))
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("audit", "repair", "verify"))
    parser.add_argument("--db", required=True)
    parser.add_argument("--scope", choices=("active", "scoring", "all"), default="active")
    parser.add_argument("--codes", nargs="*")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--start", default=KLINE_START_DATE)
    parser.add_argument("--end", default="2099-12-31")
    parser.add_argument("--report")
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--insert-missing", action="store_true")
    parser.add_argument("--allow-production", action="store_true")
    args = parser.parse_args()
    if args.command == "verify":
        conn = _connect(args.db)
        try:
            raise SystemExit(_verify(conn))
        finally:
            conn.close()
    if not args.allow_production and "pentad-data" in str(Path(args.db).resolve()):
        raise SystemExit("refusing production DB; run on a shadow copy")
    raise SystemExit(_run(args, repair=args.command == "repair"))


if __name__ == "__main__":
    main()
