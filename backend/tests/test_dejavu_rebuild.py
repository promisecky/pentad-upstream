"""dejavu 重建链路：合成官方月度包 + 日档案 → rebuild → 窗口重算，验证投影语义。

核心断言：官方包覆盖月走 parquet、缺档日用 daily gz 补（daily_supplement）、
source='rebuild'、f5 日历窗口 min_periods=3 生效（pct 需 200 样本故全空）、重放幂等。
"""

from __future__ import annotations

import gzip
import json
import os

import duckdb
import pandas as pd

from app.composition import ensure_schemas
from app.core.db import get_conn
from app.finance.marketdata_api import get_etf_dejavu_writer

DAYS = ["2027-02-01", "2027-02-02", "2027-02-03", "2027-02-04"]
CODES = ("510300.SH", "159915.SZ")


def _bars(day: str, seed: float):
    """生成一天 240 根 bar（上午 09:30~11:29 + 下午 13:00~14:59）。"""
    out = []
    for slot in range(240):
        base = 570 + slot if slot < 120 else 780 + slot - 120  # 09:30 起 / 13:00 起
        hh, mm = divmod(base, 60)
        close = 1.0 + 0.01 * ((seed + slot * 0.1) % 1.0)
        out.append((f"{day} {hh:02d}:{mm:02d}:00", close, 100.0 + slot,
                    close * 0.995, close * 1.005))  # low/high 包住 close（不触发半日作废）
    return out


def _make_archive(root: str) -> None:
    os.makedirs(os.path.join(root, "etf_mins"), exist_ok=True)
    os.makedirs(os.path.join(root, "daily"), exist_ok=True)
    rows = []
    for i, day in enumerate(DAYS):
        for j, ts in enumerate(CODES):
            for bt, c, v, lo, hi in _bars(day, seed=i * 0.3 + j * 0.05):
                rows.append((ts, bt, c, v, c * v, lo, hi))  # amount=close×vol（官方包必有）
    df = pd.DataFrame(rows, columns=["ts_code", "trade_time", "close", "vol", "amount", "low", "high"])
    con = duckdb.connect()
    con.register("t", df)
    con.execute(f"COPY t TO '{os.path.join(root, 'etf_mins', 'etf_mins_1min_2027-02.parquet')}' "
                "(FORMAT PARQUET)")
    con.close()
    # 02-05 只存在于日档案（模拟最新月官方包未发布）
    path = os.path.join(root, "daily", "etf_mins_2027-02-05.jsonl.gz")
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        for bt, c, v, lo, hi in _bars("2027-02-05", seed=0.9):
            fh.write(json.dumps({
                "code": "510300", "freq": "1min", "bar_time": bt,
                "trade_date": "2027-02-05", "close": c, "vol": v,
                "low": lo, "high": hi, "amount": None,  # 腾讯源无成交额 → close 近似
            }) + "\n")


def test_rebuild_from_files(tmp_path):
    conn = get_conn()
    ensure_schemas(conn)
    conn.executemany(
        "INSERT OR IGNORE INTO trade_calendar (date) VALUES (?)",
        [(d,) for d in DAYS + ["2027-02-05"]])
    conn.commit()
    root = str(tmp_path / "minutes")
    _make_archive(root)

    receipt = get_etf_dejavu_writer().rebuild(conn, "2027-02-01", "2027-02-05",
                                              minutes_dir=root)
    assert receipt.get("error") is None
    assert receipt["days"] == 5 and receipt["daily_supplement"] == 1
    assert receipt["months"] == ["2027-02"]
    assert receipt["rows"] == 4 * 2 + 1  # 官方包 4 天 × 2 票 + 日档案补 1 票
    r = conn.execute(
        "SELECT COUNT(*), SUM(source='rebuild'), MIN(ratio), MAX(ratio), COUNT(f5), COUNT(pct_2y) "
        "FROM etf_dejavu WHERE date BETWEEN '2027-02-01' AND '2027-02-05'").fetchone()
    assert r[0] == 9 and r[1] == 9
    assert 0.0 <= r[2] <= r[3] <= 1.0
    # f5 日历窗口：02-04 有前 3 个有效日 → 有值；02-01/02 不足 → 空；pct 需 200 样本全空
    assert r[5] == 0
    f5_days = {d for (d,) in conn.execute(
        "SELECT date FROM etf_dejavu WHERE f5 IS NOT NULL "
        "AND date BETWEEN '2027-02-01' AND '2027-02-05'")}
    assert f5_days == {"2027-02-04", "2027-02-05"}

    # 幂等：重放行数不变
    again = get_etf_dejavu_writer().rebuild(conn, "2027-02-01", "2027-02-05", minutes_dir=root)
    assert again["rows"] == 9
    assert conn.execute("SELECT COUNT(*) FROM etf_dejavu WHERE date LIKE '2027-02%'").fetchone()[0] == 9
