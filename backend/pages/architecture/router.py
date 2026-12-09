"""数据架构只读接口：表 / API / 页面 / 定时器与血缘。"""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter

from domains.shared import cache as read_model
from domains.shared.db import get_conn
from pages.architecture import spec as architecture

router = APIRouter(prefix="/api/architecture", tags=["architecture"])


@router.get("")
def get_architecture() -> dict[str, Any]:
    return architecture.payload()


@router.post("/read-model/clear")
def clear_read_model(prefix: Optional[str] = None) -> dict[str, Any]:  # noqa: UP045
    """清空 API 读模型；可选前缀（strategies/compare 等），不动任何事实表。"""
    conn = get_conn()
    read_model.ensure_schema(conn)
    if prefix:
        read_model.clear_prefix(conn, prefix)
    else:
        read_model.clear(conn)
    return {"ok": True, "prefix": prefix}
