"""「滴水穿石」频谱因子重建（只读研究）：日内成交量周期性脉冲强度。

口径（复现方正多因子系列第 24 篇，参数为公开复现版本）：
1. 取每票每日 09:31~14:57 的连续竞价分钟成交量（剔除开盘集合竞价、收盘前竞价与 14:58/14:59 结构占位）；
2. IQR 限幅去脉冲：vol 裁剪到 [Q1-1.5·IQR, Q3+1.5·IQR]，压制单点大单对频谱的污染；
3. 去均值 + Hann 窗 → rFFT 功率谱；
4. 因子 = 周期 2~5 分钟频段能量 / 总能量（频率 0.2~0.5 周期/分钟，剔除直流）。
   值越高 = 日内成交越有固定节奏 = 疑似机构分批/定频建仓（吸筹脚印）。

输出：research_intraday.duckdb 表 spectral_daily(code, trade_date, band_ratio, n_min)。
运行：cd backend && .venv/bin/python scripts/research_spectral_factor.py
"""
from __future__ import annotations

import os

import duckdb
import numpy as np
import pandas as pd

MINUTES_DB = os.environ.get(
    "PENTAD_MINUTES_DB", "/Users/huangcheng/Desktop/workspace/pentad-minutes/etf_minute.duckdb")
RESEARCH_DB = os.path.abspath(os.environ.get("PENTAD_RESEARCH_DB", "../data/research_intraday.duckdb"))

MINUTES_PER_DAY = 237  # 09:31~14:57


def compute_code(df: pd.DataFrame) -> pd.DataFrame:
    """单票：宽表(日×分钟) → 向量化 FFT → 每日 band 能量占比。"""
    wide = df.pivot_table(index="trade_date", columns="min_idx", values="vol", aggfunc="last")
    wide = wide.reindex(columns=range(MINUTES_PER_DAY))
    mat = wide.to_numpy(dtype=np.float64)
    valid = ~np.isnan(mat).any(axis=1)
    mat = np.nan_to_num(mat[valid], nan=0.0)
    if mat.shape[0] == 0:
        return pd.DataFrame()
    # IQR 限幅（逐日）
    q1 = np.percentile(mat, 25, axis=1, keepdims=True)
    q3 = np.percentile(mat, 75, axis=1, keepdims=True)
    iqr = q3 - q1
    mat = np.clip(mat, q1 - 1.5 * iqr, q3 + 1.5 * iqr)
    # 去均值 + Hann 窗
    mat = mat - mat.mean(axis=1, keepdims=True)
    mat = mat * np.hanning(mat.shape[1])
    # rFFT 功率谱与 2~5 分钟周期带能量占比
    spec = np.abs(np.fft.rfft(mat, axis=1)) ** 2
    freqs = np.fft.rfftfreq(mat.shape[1], d=1.0)
    band = (freqs >= 0.2) & (freqs <= 0.5)
    ratio = spec[:, band].sum(axis=1) / (spec[:, 1:].sum(axis=1) + 1e-12)
    return pd.DataFrame({
        "trade_date": wide.index[valid],
        "band_ratio": ratio,
        "n_min": mat.shape[1],
    })


def main() -> None:
    mc = duckdb.connect(MINUTES_DB, read_only=True)
    codes = [r[0] for r in mc.execute("SELECT DISTINCT code FROM minute_bars ORDER BY code").fetchall()]
    print(f"共 {len(codes)} 只标的")
    out = duckdb.connect(RESEARCH_DB)
    out.execute("CREATE TABLE IF NOT EXISTS spectral_daily("
                "code VARCHAR, trade_date DATE, band_ratio DOUBLE, n_min INT)")
    out.execute("DELETE FROM spectral_daily")  # 幂等重建
    buf, n = [], 0
    for i, code in enumerate(codes):
        df = mc.execute(f"""
            SELECT trade_date,
                   CASE WHEN hour(bar_time) < 12
                        THEN hour(bar_time)*60 + minute(bar_time) - 571
                        ELSE hour(bar_time)*60 + minute(bar_time) - 571 - 90 END AS min_idx,
                   vol
            FROM minute_bars
            WHERE code='{code}'
              AND bar_time::TIME >= TIME '09:31:00' AND bar_time::TIME <= TIME '14:57:00'
        """).df()
        if df.empty:
            continue
        res = compute_code(df)
        if res.empty:
            continue
        res["code"] = code
        buf.append(res[["code", "trade_date", "band_ratio", "n_min"]])
        n += len(res)
        if len(buf) >= 100:
            allrows = pd.concat(buf)
            out.register("chunk", allrows)
            out.execute("INSERT INTO spectral_daily SELECT * FROM chunk")
            buf = []
            print(f"  {i+1}/{len(codes)} 已写入 {n:,} 行", flush=True)
    if buf:
        allrows = pd.concat(buf)
        out.register("chunk", allrows)
        out.execute("INSERT INTO spectral_daily SELECT * FROM chunk")
    print(f"完成：spectral_daily 共 {n:,} 行 → {RESEARCH_DB}")
    print(out.execute("""
        SELECT MIN(trade_date), MAX(trade_date), COUNT(DISTINCT code),
               ROUND(AVG(band_ratio),4), ROUND(MEDIAN(band_ratio),4)
        FROM spectral_daily""").fetchone())


if __name__ == "__main__":
    main()
