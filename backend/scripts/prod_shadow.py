"""在生产快照上做全量计算，再把派生表回传到生产。

生产 ECS 只有 1C2G，禁止直接跑全量 `core_backfill.rebuild(full=True)` /
`strategy_sync.sync_all`。本脚本把流程固定为：

    snapshot -> rebuild -> export -> import

- snapshot: 用 SQLite backup API 从生产库取一致性快照（不阻塞服务）；
- rebuild: 在本地 shadow 目录跑全量 core + strategy 重建；
- export: 只导出派生表到一个小 SQLite 文件；
- import: 在生产库事务内替换派生表，并清空 API 读模型缓存。

示例：

    cd backend
    ../.venv/bin/python scripts/prod_shadow.py snapshot
    ../.venv/bin/python scripts/prod_shadow.py rebuild
    ../.venv/bin/python scripts/prod_shadow.py export
    ../.venv/bin/python scripts/prod_shadow.py import --yes

也可以 `all --yes` 一次跑完。快照/导出文件默认在 `/tmp/pentad-shadow/`。
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

TABLES = (
    "fact_macro_daily",
    "fact_macro_breadth",
    "factor_defense_daily",
    "fitted_core_summary",
    "fitted_core_pick",
    "fitted_core_override",
    "fitted_core_override_pick",
    "strategy_state",
    "strategy_holding",
    "strategy_trade",
    "strategy_event",
    "strategy_nav",
    "strategy_ranking",
    "strategy_state_daily",
    "strategy_position_daily",
    "strategy_trade_ledger",
    "strategy_ledger_period",
    "strategy_ledger_period_meta",
)
DAILY_TABLES = ("fitted_daily_summary", "fitted_daily_pick")


def _tables(include_daily: bool) -> tuple[str, ...]:
    return TABLES + DAILY_TABLES if include_daily else TABLES

DEFAULT_HOST = "root@47.93.237.127"
DEFAULT_REMOTE_HOME = "/root/pentad-data"
DEFAULT_REMOTE_BACKEND = "/root/pentad/backend"
DEFAULT_WORKDIR = Path("/tmp/pentad-shadow")


def _run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
    print("+", " ".join(cmd), flush=True)
    return subprocess.run(cmd, check=True, text=True, **kwargs)


def _workdir(value: str | None) -> Path:
    return Path(value).expanduser().resolve() if value else DEFAULT_WORKDIR


def _home(workdir: Path) -> Path:
    home = workdir / "home"
    home.mkdir(parents=True, exist_ok=True)
    return home


def snapshot(args: argparse.Namespace) -> None:
    workdir = _workdir(args.workdir)
    home = _home(workdir)
    # /tmp 在生产是 836MB tmpfs，574MB 的库备份会撑满；放到 /root 所在的系统盘。
    remote_tmp = f"/root/pentad-shadow-{time.strftime('%Y%m%d-%H%M%S')}.db"
    script = f"""
import sqlite3
src = sqlite3.connect("file:{args.remote_home}/dailyscope.db?mode=ro", uri=True)
dst = sqlite3.connect({remote_tmp!r})
src.backup(dst)
dst.close()
src.close()
print({remote_tmp!r})
"""
    _run(
        [
            "ssh",
            args.host,
            f"cd {args.remote_backend} && DAILYSCOPE_HOME={args.remote_home} "
            f"../.venv/bin/python -",
        ],
        input=script,
    )
    local_tmp = home / "dailyscope.db"
    _run(["scp", f"{args.host}:{remote_tmp}", str(local_tmp)])
    _run(["ssh", args.host, f"rm -f {remote_tmp}"])
    (workdir / "rebuild.json").unlink(missing_ok=True)
    print(f"shadow snapshot: {local_tmp}")
    (workdir / "workdir.txt").write_text(str(workdir), encoding="utf-8")


def rebuild(args: argparse.Namespace) -> None:
    workdir = _workdir(args.workdir)
    db = workdir / "home" / "dailyscope.db"
    if not db.exists():
        raise SystemExit(f"shadow snapshot not found: {db}")
    backend = Path(__file__).resolve().parents[1]
    env = {
        **os.environ,
        "DAILYSCOPE_HOME": str(db.parent),
        "PYTHONPATH": str(backend),
    }
    daily = """
from pipelines.build import daily_records
print("daily", daily_records.rebuild(conn), flush=True)
""" if args.include_daily else ""
    code = f"""
from domains.shared.db import get_conn
from pipelines.build import core_nodes as core_backfill
from pipelines.build import macro_facts
from pipelines.build import strategy_sync
from domains.macro import snapshot as macro_snapshot

conn = get_conn()
print("macro", macro_facts.rebuild_macro(conn), flush=True)
{daily}
print("core", core_backfill.rebuild(conn, full=True), flush=True)
print("sync", strategy_sync.sync_all(conn), flush=True)
print("breadth", macro_snapshot.materialize_latest(conn, force=True), flush=True)
"""
    _run([sys.executable, "-c", code], env=env, cwd=str(backend))
    if str(backend) not in sys.path:
        sys.path.insert(0, str(backend))
    from pipelines.build import core_nodes as core_backfill

    daily_rule_version = None
    if args.include_daily:
        from pipelines.build import daily_records

        daily_rule_version = daily_records.RULE_VERSION
    (workdir / "rebuild.json").write_text(
        json.dumps(
            {
                "rule_version": core_backfill.RULE_VERSION,
                "daily_rule_version": daily_rule_version,
                "rebuilt_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
        ),
        encoding="utf-8",
    )
    print(f"shadow rebuild complete: {db}")


def export(args: argparse.Namespace) -> None:
    workdir = _workdir(args.workdir)
    src = workdir / "home" / "dailyscope.db"
    out = Path(args.out).expanduser() if args.out else workdir / "derived.sqlite"
    if not src.exists():
        raise SystemExit(f"shadow snapshot not found: {src}")
    if out.exists():
        out.unlink()
    import sqlite3

    # 防止把生产快照里的旧方法派生表直接回传；必须先在 shadow 上 rebuild。
    backend = Path(__file__).resolve().parents[1]
    if str(backend) not in sys.path:
        sys.path.insert(0, str(backend))
    from pipelines.build import core_nodes as core_backfill

    marker = workdir / "rebuild.json"
    if not marker.exists():
        raise SystemExit("shadow has not been rebuilt; run `rebuild` before `export`")
    marker_data = json.loads(marker.read_text(encoding="utf-8"))
    if marker_data.get("rule_version") != core_backfill.RULE_VERSION:
        raise SystemExit(
            f"shadow was rebuilt with {marker_data.get('rule_version')}, "
            f"local is {core_backfill.RULE_VERSION}; run `rebuild` again"
        )

    shadow = sqlite3.connect(str(src))
    versions = {
        str(row[0])
        for row in shadow.execute("SELECT DISTINCT rule_version FROM fitted_core_summary")
        if row[0] is not None
    }
    daily_versions = {
        str(row[0])
        for row in shadow.execute("SELECT DISTINCT rule_version FROM fitted_daily_summary")
        if row[0] is not None
    }
    shadow.close()
    if versions != {core_backfill.RULE_VERSION}:
        raise SystemExit(
            f"shadow derived version {sorted(versions)} != local {core_backfill.RULE_VERSION}; "
            "run `rebuild` first"
        )
    if args.include_daily:
        from pipelines.build import daily_records

        if daily_versions != {daily_records.RULE_VERSION}:
            raise SystemExit(
                f"shadow daily version {sorted(daily_versions)} != local {daily_records.RULE_VERSION}; "
                "run `rebuild --include-daily` first"
            )
        if marker_data.get("daily_rule_version") != daily_records.RULE_VERSION:
            raise SystemExit("shadow was not rebuilt with --include-daily; run rebuild again")

    tables = _tables(args.include_daily)
    conn = sqlite3.connect(str(out))
    conn.execute("ATTACH DATABASE ? AS shadow", (str(src),))
    for table in tables:
        exists = conn.execute(
            "SELECT 1 FROM shadow.sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        if not exists:
            raise SystemExit(f"missing shadow table: {table}")
        conn.execute(f'CREATE TABLE "{table}" AS SELECT * FROM shadow."{table}"')
    conn.commit()
    counts = {table: conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0] for table in tables}
    conn.close()
    print(f"derived export: {out}")
    print(json.dumps(counts, ensure_ascii=False, indent=2))


def import_derived(args: argparse.Namespace) -> None:
    workdir = _workdir(args.workdir)
    local = Path(args.export_path).expanduser() if args.export_path else workdir / "derived.sqlite"
    if not local.exists():
        raise SystemExit(f"derived export not found: {local}")
    if not args.yes:
        raise SystemExit("refusing production import without --yes")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    remote_tmp = f"/root/pentad-derived-{stamp}.db"
    _run(["scp", str(local), f"{args.host}:{remote_tmp}"])
    payload = json.dumps(
        {
            "tables": list(_tables(args.include_daily)),
            "export": remote_tmp,
            "clear_adjust_rebuild": bool(args.include_daily),
        }
    )
    remote_code = f"""
import json, os, sqlite3, time
from domains.shared.db import get_conn
from domains.shared import cache as read_model

spec = json.loads({payload!r})
conn = get_conn()
backup_dir = os.path.dirname(os.environ.get("DAILYSCOPE_HOME", "/root/pentad-data"))
backup_path = os.path.join(backup_dir, "pentad-data-backup-" + time.strftime("%Y%m%d-%H%M%S") + ".db")
backup = sqlite3.connect(backup_path)
conn.backup(backup)
backup.close()
print("backup", backup_path, flush=True)
conn.execute("ATTACH DATABASE ? AS src", (spec["export"],))
conn.execute("BEGIN IMMEDIATE")
try:
    for table in spec["tables"]:
        main_cols = [row[1] for row in conn.execute(f'PRAGMA main.table_info("{{table}}")')]
        src_cols = [row[1] for row in conn.execute(f'PRAGMA src.table_info("{{table}}")')]
        if set(main_cols) != set(src_cols):
            raise RuntimeError(f"column set mismatch for {{table}}: {{main_cols}} != {{src_cols}}")
        cols = ", ".join('"' + col.replace('"', '""') + '"' for col in src_cols)
        conn.execute(f'DELETE FROM main."{{table}}"')
        conn.execute(f'INSERT INTO main."{{table}}" ({{cols}}) SELECT {{cols}} FROM src."{{table}}"')
    conn.commit()
except Exception:
    conn.rollback()
    raise
finally:
    conn.execute("DETACH DATABASE src")
read_model.bump_read_models(conn)
if spec.get("clear_adjust_rebuild"):
    with conn:
        conn.execute("DELETE FROM app_meta WHERE key='adjust_rebuild_since'")
print("imported", len(spec["tables"]), "tables", flush=True)
for table in spec["tables"]:
    print(table, conn.execute(f'SELECT COUNT(*) FROM "{{table}}"').fetchone()[0], flush=True)
"""
    _run(
        [
            "ssh",
            args.host,
            f"cd {args.remote_backend} && DAILYSCOPE_HOME={args.remote_home} "
            f"../.venv/bin/python -",
        ],
        input=remote_code,
    )
    _run(["ssh", args.host, f"rm -f {remote_tmp}"])
    print("derived import complete")


def all_steps(args: argparse.Namespace) -> None:
    workdir = _workdir(args.workdir)
    args.workdir = str(workdir)
    snapshot(args)
    rebuild(args)
    export(args)
    if args.out:
        args.export_path = args.out
    import_derived(args)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--remote-home", default=DEFAULT_REMOTE_HOME)
    parser.add_argument("--remote-backend", default=DEFAULT_REMOTE_BACKEND)
    parser.add_argument("--workdir", help="shadow directory (default: /tmp/pentad-shadow-<time>)")
    sub = parser.add_subparsers(dest="command", required=True)

    for name in ("snapshot", "rebuild", "export", "import", "all"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--host", default=argparse.SUPPRESS)
        cmd.add_argument("--remote-home", default=argparse.SUPPRESS)
        cmd.add_argument("--remote-backend", default=argparse.SUPPRESS)
        cmd.add_argument("--workdir", default=argparse.SUPPRESS)
        cmd.add_argument("--include-daily", action="store_true", help="同时重建/导出 fitted_daily_*")
        if name in ("export", "all"):
            cmd.add_argument("--out", help="derived sqlite output path")
        if name in ("import", "all"):
            cmd.add_argument("--yes", action="store_true", help="confirm production write")
        if name in ("import", "all"):
            cmd.add_argument("--export-path", help="derived sqlite input path")

    args = parser.parse_args()
    if args.command == "snapshot":
        snapshot(args)
    elif args.command == "rebuild":
        rebuild(args)
    elif args.command == "export":
        export(args)
    elif args.command == "import":
        import_derived(args)
    else:
        all_steps(args)


if __name__ == "__main__":
    main()
