"""RefreshMacroHpi：刷新机构共识四象限日度事实（`fact_macro_hpi_daily` 唯一写用例）。"""

from __future__ import annotations

from typing import Any

from app.finance.macro_api import MacroWriter


class RefreshMacroHpi:
    """按交易日计算并写入 HPI 四象限一行（只记录不决策）。

    业务作用：把三腿（指数/进攻/防御）的"位置×共识"读数与冻结信号位（S1/S2/SPLIT）
    沉淀为宏观日度事实，供宏观页簇密度面板与 2027 预注册复验使用。调度在 19:10
    任务链中、`RefreshEtfDejavu` 之后串行执行（当日 pct_2y 已刷新）；历史区间回填
    复用同一函数走 scripts/backfill_hpi_quadrant.py，不另开设入口。
    输入：day=交易日（YYYY-MM-DD）。
    输出：{"day", "written": bool}；三腿任一缺 dejavu 读数时 written=False。
    副作用：仅幂等 upsert `fact_macro_hpi_daily` 当日行；纯表计算，不联网、
    不触碰 L1 原始表与其他 snapshot/官方表。
    失败：不抛错——缺读数当日跳过即为正确语义（台账断档如实反映数据可用性），
    回执交 TaskRunner 记录，Ops 页可见。
    实现落点：`finance/macro/hpi.py`（经 `MacroWriter.write_hpi`）。
    """

    def __init__(self, macro_writer: MacroWriter, calendar: Any) -> None:
        self.macro_writer = macro_writer
        self.calendar = calendar

    def run(self, day: str, report: Any = None) -> dict[str, Any]:
        written = self.macro_writer.write_hpi(day)
        if report:
            report(f"HPI 象限 {day}：{'写入' if written else '缺腿跳过'}")
        return {"day": day, "written": written}

    def run_range(self, start: str, end: str, report: Any = None) -> dict[str, Any]:
        """按区间重放象限行（rebuild 任务链尾步；与 scripts/backfill 同一函数，纯表计算）。

        输入：start/end=交易日区间；须在 `RebuildEtfDejavu` 之后执行（读 pct_2y）。
        输出：{"start", "end", "written", "skipped"}；缺腿日计入 skipped 不抛错。
        副作用：仅幂等 upsert `fact_macro_hpi_daily` 区间行。
        """
        days = self.calendar.trading_days(start, end)
        written = 0
        for d in days:
            if self.macro_writer.write_hpi(d):
                written += 1
        if report:
            report(f"HPI 区间重放 {start}~{end}：写入 {written}/{len(days)}")
        return {"start": start, "end": end, "written": written, "skipped": len(days) - written}
