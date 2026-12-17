"""全天候今日预估主流程：类型化请求 → step_day → 强类型结果；只读不落库。

`build_today_preview` 是 preview 子包的主方法：
1. `facts.build_preview_input`：从类型化请求组装 `DayFacts`；
2. `step_day`：复用正式引擎全部规则；
3. `payload.build_preview_payload`：把 `DayResult` 加工成 `PreviewResult`。
"""

from __future__ import annotations

import sqlite3

from app.finance.allweather.engine.step import step_day
from app.finance.allweather.runtime.preview.facts import (
    PreviewBlocked,
    build_preview_input,
)
from app.finance.allweather.runtime.preview.models import PreviewRequest, PreviewResult
from app.finance.allweather.runtime.preview.payload import (
    blocked_result,
    build_preview_payload,
)


def build_today_preview(
    conn: sqlite3.Connection,
    request: PreviewRequest,
) -> PreviewResult:
    """主方法：组装输入 → step_day → 输出强类型预估结果；只读不写官方表。"""
    prepared = build_preview_input(conn, request)
    if isinstance(prepared, PreviewBlocked):
        return blocked_result(
            prepared.reason,
            request.day,
            previous_day=prepared.previous_day,
            state_date=prepared.state_date,
        )
    result = step_day(prepared.state, prepared.facts)
    return build_preview_payload(conn, prepared, result)
