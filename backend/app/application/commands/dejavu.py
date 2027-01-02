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


class RebuildEtfDejavu:
    """从分钟档案文件按区间重建 `etf_dejavu`（表是档案的投影，可删可重放）。

    业务作用：冷启动入库与口径变更（compute_ratio 阈值/槽位规则调整）后的全量重放——
    与全天候 `run_allweather_numpy` 同构：日更 patch（19:10 RefreshEtfDejavu）走当天文件，
    初始化 rebuild 走历史文件，两者共享同一计算核与同一写入口（SOP 单一写者）。
    输入：start/end=交易日区间；档案命名契约见 `marketdata_api.EtfDejavuWriter.rebuild`
    （官方月度包优先，自采日文件补最新月）；档案由 pentad-minutes 采集或 OSS 拉取落盘，
    "把文件放到位"是运维步骤，本用例只认约定目录，不负责下载。
    输出：rebuild 回执（days/rows/months/daily_supplement/windows）；档案未配置返回 error 字段。
    副作用：仅经唯一写入口 upsert `etf_dejavu` 并全表重算 f5/pct_2y；
    不写象限表——HPI 重放由 `RefreshMacroHpi.run_range` 在同一任务链后续执行。
    失败：不抛错；缺档案的交易日在回执中跳过，交 Ops 页观察。
    实现落点：`marketdata/dejavu.py::rebuild`。
    """

    def __init__(self, dejavu_writer: EtfDejavuWriter) -> None:
        self.dejavu_writer = dejavu_writer

    def run(self, start: str, end: str, report: Any = None,
            minutes_dir: str | None = None) -> dict[str, Any]:
        conn = get_conn()
        return self.dejavu_writer.rebuild(conn, start, end, report=report, minutes_dir=minutes_dir)
