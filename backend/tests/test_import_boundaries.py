"""模块边界：domains 不反向依赖 pages/pipelines/legacy；页面不碰旧顶层包。"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _module(path: Path) -> str:
    return ".".join(path.relative_to(ROOT).with_suffix("").parts)


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            out.add(node.module)
        elif isinstance(node, ast.Import):
            out.update(alias.name for alias in node.names)
    return out


def _py_files() -> list[Path]:
    return [
        p
        for p in ROOT.rglob("*.py")
        if "__pycache__" not in p.parts and p.parts[0] not in {"tests", "seed", "scripts"}
    ]


def test_no_old_top_level_packages() -> None:
    old = ("data.", "services.", "domain.", "ops.")
    for path in _py_files():
        for module in _imports(path):
            assert not module.startswith(old), (path, module)
            assert module.split(".")[0] not in {"data", "services", "domain", "ops"}, (path, module)


def test_domains_do_not_import_upper_layers() -> None:
    for path in _py_files():
        module = _module(path)
        if not module.startswith("domains"):
            continue
        for imported in _imports(path):
            assert not imported.startswith(("pages", "pipelines", "legacy")), (path, imported)


def test_legacy_does_not_import_pages_or_pipelines() -> None:
    for path in _py_files():
        module = _module(path)
        if not module.startswith("legacy"):
            continue
        for imported in _imports(path):
            assert not imported.startswith(("pages", "pipelines")), (path, imported)


def test_pages_do_not_import_pipelines_except_jobs_admin() -> None:
    for path in _py_files():
        module = _module(path)
        if not module.startswith("pages"):
            continue
        # jobs 是数据任务入口；trades 目前复用账本管线的只读聚合。
        if module.startswith(("pages.jobs", "pages.strategy.trades", "pages.strategy.backtest")):
            continue
        for imported in _imports(path):
            assert not imported.startswith("pipelines"), (path, imported)
