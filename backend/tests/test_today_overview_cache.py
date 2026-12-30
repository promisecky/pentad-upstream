"""今日页聚合缓存：指纹命中复用、快照写入失效、显式 now 绕过。"""

from __future__ import annotations

from datetime import datetime

from app.application.queries import today_overview as overview_mod
from app.application.queries.today_overview import TodayOverviewQueries
from app.composition import build_readers, ensure_schemas
from app.core.db import get_conn
from app.finance.today_api import PREVIEW_KIND, get_today_writer


def setup_module(_mod) -> None:
    ensure_schemas()
    overview_mod._CACHE.clear()


def test_cache_hit_returns_same_object() -> None:
    q = TodayOverviewQueries(build_readers())
    first = q.overview()
    second = q.overview()
    assert first is second  # 指纹未变：复用同一 dict（只读契约）


def test_snapshot_write_invalidates_cache() -> None:
    q = TodayOverviewQueries(build_readers())
    before = q.overview()
    day = datetime.now().date().isoformat()
    get_today_writer().save_snapshot(
        get_conn(), PREVIEW_KIND, day, f"{day} 23:59:59", {"status": "ok"}
    )
    after = q.overview()
    assert after is not before  # snapshot_at 指纹变化 → 重新组装


def test_explicit_now_bypasses_cache() -> None:
    q = TodayOverviewQueries(build_readers())
    moment = datetime(2026, 1, 5, 10, 0)
    a = q.overview(now=moment)
    b = q.overview(now=moment)
    assert a is not b  # 测试/回放路径永远现算
    assert q.context(now=moment) is not q.context(now=moment)


def test_context_cached_by_fingerprint() -> None:
    q = TodayOverviewQueries(build_readers())
    assert q.context() is q.context()
