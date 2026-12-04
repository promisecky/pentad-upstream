"""数据架构只读接口：表 / API / 页面 / 定时器与血缘。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from services import architecture

router = APIRouter(prefix="/api/architecture", tags=["architecture"])


@router.get("")
def get_architecture() -> dict[str, Any]:
    return architecture.payload()
