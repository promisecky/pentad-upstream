"""记录页 HTTP 适配：全天候区间走势只读读模型。"""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, HTTPException

from app.application.queries import records as records_query

router = APIRouter(prefix="/api/records", tags=["records"])


@router.get("/overview")
def overview(
    start: Optional[str] = None,  # noqa: UP045
    end: Optional[str] = None,  # noqa: UP045
) -> dict[str, Any]:
    """全天候区间净值、回撤与宏观四象限输入。"""
    try:
        return records_query.overview(start=start, end=end)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
