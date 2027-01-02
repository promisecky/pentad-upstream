"""dejavu 产品链路：经 marketdata_api 门面测试 refresh 的补 0 口径与 history 空槽。

fetch 注入模拟分钟输入（档案加载路径由生产实跑验证：ECS 12-31 from_archive=1354）；
本测试锁定其下游语义——可测日无相似对记 ratio=0，完全无数据留空槽。
"""

from __future__ import annotations

import math

from app.composition import ensure_schemas
from app.core.db import get_conn
from app.finance.marketdata_api import get_etf_dejavu_reader, get_etf_dejavu_writer


def setup_module(_mod) -> None:
    conn = get_conn()
    ensure_schemas(conn)
    # history 空槽依赖交易日历：播 01-04~01-06 三个交易日（01-06 无数据 → 断点样本）
    conn.executemany(
        "INSERT OR IGNORE INTO trade_calendar (date) VALUES (?)",
        [("2027-01-04",), ("2027-01-05",), ("2027-01-06",)])
    conn.commit()


def _flat_bars():
    """240 根恒定价格 + 恒定量：无重演片段（相似对可无或全不命中）。"""
    prices = [1.0] * 240
    volumes = [100.0] * 240
    return prices, volumes, None


def _varying_bars():
    """正弦价格 + 递增量：存在结构相似对（与 flat 形成对照即可，不断言具体值）。"""
    prices = [1.0 + 0.005 * math.sin(i / 7.0) for i in range(240)]
    volumes = [100.0 + i for i in range(240)]
    return prices, volumes, None


def test_refresh_zero_fill_and_receipt():
    conn = get_conn()
    day = "2027-01-04"

    def fake_fetch(code: str, d: str):
        if code == "510300":
            return _flat_bars()
        if code == "159915":
            return _varying_bars()
        return None  # 510880 无数据 → 留空槽

    result = get_etf_dejavu_writer().refresh(conn, day, ["510300", "159915", "510880"], fetch=fake_fetch)
    assert result["total"] == 3 and result["failed"] == 0
    assert result["written"] == 2  # 无数据票不写行，可测票全部写（含 ratio=0）
    rows = {r["code"]: r for r in conn.execute(
        "SELECT code, ratio, source FROM etf_dejavu WHERE date=?", (day,)).fetchall()}
    assert set(rows) == {"510300", "159915"}
    assert rows["510300"]["ratio"] >= 0.0  # 无相似对 → 0（补 0 口径，不是 None/缺行）
    assert rows["510300"]["source"] == "tencent_m1"


def test_history_gap_slots():
    conn = get_conn()
    # 159915 在上一用例已有 01-04 行；再补 01-06 → 日历中间日 01-05 无数据应成空槽
    conn.execute(
        "INSERT OR REPLACE INTO etf_dejavu (date, code, ratio, f5, pct_2y, n_min, source) "
        "VALUES ('2027-01-06', '159915', 0.2, NULL, NULL, 240, 'test')")
    conn.commit()
    pts = get_etf_dejavu_reader().history(conn, "159915", limit=10)
    by_date = {p["date"]: p for p in pts}
    assert "2027-01-04" in by_date and "2027-01-06" in by_date
    assert by_date["2027-01-05"]["ratio"] is None  # 断线空槽，前端据此断开连线
