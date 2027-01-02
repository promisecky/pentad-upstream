"""RefreshEtfDejavu：刷新 ETF 日内路径重复度物化表（`etf_dejavu` 唯一写用例）。"""

from __future__ import annotations

from typing import Any

from app.core.db import get_conn
from app.finance.classification_api import ClassificationReader
from app.finance.marketdata_api import EtfDejavuWriter


class RefreshEtfDejavu:
    """按交易日刷新股票型 ETF 池的 dejavu（分钟输入：pentad-minutes 档案优先，腾讯兜底）。

    业务作用：为 ETF 详情页"路径重复度"仪表与 HPI 象限层提供日频事实；调度在盘后
    （15:35 采集器已落档案）每交易日跑一次，也可手动补历史区间（逐日提交，f5/pct
    依赖表内历史顺序）。
    输入：day=目标交易日（YYYY-MM-DD）。标的池由 ClassificationReader 的权益池口径给出，
    与排名/宏观共用同一 `is_equity_etf` 谓词。
    输出：{"day", "total", "written", "failed", "from_archive"} 刷新回执。
    副作用：仅 upsert `etf_dejavu`（唯一写入口）；档案命中的票不联网，缺档票每票最多
    1 次腾讯 m1 请求，单票失败计数不中断整批；不触碰 L1、官方表与 snapshot。
    HPI 象限已拆到 `RefreshMacroHpi`（macro 域），由同一调度任务链先后触发。
    失败：档案与网络双缺失时 written=0、failed≈total，回执交 TaskRunner 记录，任务本身不抛。
    实现落点：`marketdata/dejavu.py::EtfDejavuService.refresh`。
    """

    def __init__(self, dejavu_writer: EtfDejavuWriter, classification: ClassificationReader) -> None:
        self.dejavu_writer = dejavu_writer
        self.classification = classification

    def run(self, day: str, report: Any = None) -> dict[str, Any]:
        conn = get_conn()
        codes = self.classification.equity_universe()
        if report:
            report(f"dejavu 刷新 {day}：权益池 {len(codes)} 只")
        return self.dejavu_writer.refresh(conn, day, codes, report=report)
