"""全天候今日预估：与正式日度共用 `step_day`，只读不落库。

主流程只做三件事：
1. `preview_facts.build_preview_input`：从盘中宏观/排名/行情组装 `DayFacts`；
2. `step_day`：复用正式引擎全部规则；
3. `preview_payload.build_preview_payload`：把 `DayResult` 加工成页面 JSON。
"""

from __future__ import annotations

import sqlite3
from typing import Any

from app.finance.allweather.engine.step import step_day

# 同时重导出旧私有函数名，兼容既有测试/内部引用；新代码直接从子模块导入。
from app.finance.allweather.runtime.preview_facts import (  # noqa: F401
    PreviewBlocked,
    _attack_day,
    _defense_day,
    _macro_for_snapshot,
    _payload_live,
    _payload_rows,
    _quotes,
    build_preview_input,
)
from app.finance.allweather.runtime.preview_payload import (  # noqa: F401
    _pnl_rows,
    _position_return,
    _previous_closes,
    _price_meta,
    blocked_payload,
    build_preview_payload,
)

_blocked_payload = blocked_payload


def build_today_preview(
    conn: sqlite3.Connection,
    day: str,
    *,
    market: dict[str, Any] | None,
    attack_payload: dict[str, Any] | None,
    defense_payload: dict[str, Any] | None,
) -> dict[str, Any]:
    """主方法：组装输入 → step_day → 输出展示 payload；只读不写官方表。"""
    prepared = build_preview_input(
        conn,
        day,
        market=market,
        attack_payload=attack_payload,
        defense_payload=defense_payload,
    )
    if isinstance(prepared, PreviewBlocked):
        return blocked_payload(
            prepared.reason,
            day,
            previous_day=prepared.previous_day,
            state_date=prepared.state_date,
        )
    result = step_day(prepared.state, prepared.facts)
    return build_preview_payload(
        conn,
        day,
        market=market,
        prepared=prepared,
        result=result,
    )
