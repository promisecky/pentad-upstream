"""HPI 机构共识四象限：市场级 L2 事实（只记录不决策）。

分层位置：输入为 marketdata 域两张表——`etf_dejavu.pct_2y`（机构共识读数，T-1 因果分位）
与 `etf_daily` 收盘（120 日区间分位=位置读数）；输出 `fact_macro_hpi_daily` 每日一行。
纯表计算：不联网、不读分钟档案，因此宏观 NumPy 重建不涉及本表（生命周期不同），
唯一写者为 `RefreshMacroHpi` 用例（19:10 任务链，在 dejavu 刷新之后串行执行）。

信号冻结口径（2026-12 研究定稿，见 docs/research-herd-hpi.md）：
- S1 = 进攻腿高位共识（off_herd>0.9 且 off_pos>0.8）→ 派发簇原型，前瞻跑输；
- S2 = 指数腿低位共识并集（idx_pos<0.2 且（idx_herd>0.9 或 mkt_hf>0.20））→ 吸筹簇，前瞻修复；
- SPLIT = 指数共识且进攻/防御共识中较低者<0.5 → 结构分裂（指数齐步走、板块走新路）。
三腿任一缺当日 pct_2y 读数则整行不写（断档如实反映，不补 0、不插值）。
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any

from app.finance.data.macro_schema import T_FACT_MACRO_HPI
from app.finance.data.marketdata_schema import T_ETF_DAILY, T_ETF_DEJAVU

# 三腿固定标的：指数（沪深300）/ 进攻（创业板）/ 防御（红利），与研究口径一致。
LEGS = (("idx", "510300"), ("off", "159915"), ("def", "510880"))


def compute_quadrant(conn: sqlite3.Connection, day: str) -> dict[str, Any] | None:
    """算某日三腿的（位置, 共识）读数与冻结信号位。

    输入：day=交易日；位置=120 日收盘区间分位（不足 60 个样本视为无效）；
    共识=当日 `etf_dejavu.pct_2y`；全市场共识份额 mkt_hf=当日 pct_2y>0.9 的票数占比。
    输出：`fact_macro_hpi_daily` 一行字典；三腿任一缺读数返回 None（调用方跳过写入）。
    副作用：只读。
    """
    out: dict[str, Any] = {"date": day}
    for tag, code in LEGS:
        row = conn.execute(
            f"SELECT pct_2y FROM {T_ETF_DEJAVU} WHERE code=? AND date=?", (code, day)).fetchone()
        px = conn.execute(
            f"SELECT close FROM {T_ETF_DAILY} WHERE code=? AND date<=? ORDER BY date DESC LIMIT 120",
            (code, day)).fetchall()
        if row is None or row[0] is None or len(px) < 60:
            return None
        closes = [r[0] for r in px]
        lo, hi = min(closes), max(closes)
        out[f"{tag}_pos"] = (closes[0] - lo) / (hi - lo) if hi > lo else 0.5
        out[f"{tag}_herd"] = row[0]
    mkt = conn.execute(
        f"SELECT COUNT(*), SUM(CASE WHEN pct_2y > 0.9 THEN 1 ELSE 0 END) "
        f"FROM {T_ETF_DEJAVU} WHERE date=? AND pct_2y IS NOT NULL", (day,)).fetchone()
    out["mkt_n"] = int(mkt[0] or 0)
    out["mkt_hf"] = (mkt[1] or 0) / mkt[0] if mkt[0] else None
    # S2 冻结为并集口径（t=+3.01 优于单腿/全市场/交集）：指数自身共振 或 全市场共识高三档
    mkt_high = bool(out["mkt_hf"] is not None and out["mkt_hf"] > 0.20)
    out["s1"] = int(out["off_herd"] > 0.9 and out["off_pos"] > 0.8)
    out["s2"] = int(out["idx_pos"] < 0.2
                    and (out["idx_herd"] > 0.9 or mkt_high))
    out["split"] = int(out["idx_herd"] > 0.9
                       and sorted([out["off_herd"], out["def_herd"]])[0] < 0.5)
    return out


def upsert_hpi(conn: sqlite3.Connection, row: dict[str, Any]) -> None:
    """`fact_macro_hpi_daily` 唯一写入口（日更任务与历史回填共用）。幂等覆盖。"""
    conn.execute(
        f"INSERT OR REPLACE INTO {T_FACT_MACRO_HPI} "
        "(date, idx_pos, idx_herd, off_pos, off_herd, def_pos, def_herd, mkt_hf, mkt_n, "
        " s1, s2, split, generated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (row["date"], row["idx_pos"], row["idx_herd"], row["off_pos"], row["off_herd"],
         row["def_pos"], row["def_herd"], row.get("mkt_hf"), row.get("mkt_n", 0),
         row["s1"], row["s2"], row["split"],
         datetime.now().strftime("%Y-%m-%d %H:%M:%S")))


def hpi_series(conn: sqlite3.Connection, limit: int = 500) -> list[dict[str, Any]]:
    """机构共识四象限日度事实时序（升序，最近 limit 天）。只读。

    簇密度线（S1 滚动 20 日 / S2 滚动 10 日）是前端视图口径，不在事实层物化。
    """
    rows = conn.execute(
        f"SELECT date, idx_pos, idx_herd, off_pos, off_herd, def_pos, def_herd, "
        f"mkt_hf, mkt_n, s1, s2, split "
        f"FROM {T_FACT_MACRO_HPI} ORDER BY date DESC LIMIT ?", (limit,)).fetchall()
    keys = ("date", "idx_pos", "idx_herd", "off_pos", "off_herd", "def_pos", "def_herd",
            "mkt_hf", "mkt_n", "s1", "s2", "split")
    return [dict(zip(keys, r)) for r in reversed(rows)]
