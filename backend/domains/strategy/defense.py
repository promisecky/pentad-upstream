"""动态防御篮子选择（预览与 live 策略共用）。

不是自动交易；`build_at(as_of)` 只用 <= as_of 的数据计算：
- breadth60 < 30% 且沪深300 < MA250 风险状态；
- 候选 ETF 的下跌捕获率/beta/波动/回撤；
- 通过硬底线后按防御分数排序；选 top3 时跳过 MA60 水下标的（不改其他标分数）；
- 40% 动态权益 + 60% 国债，inverse-vol 权重。
  （40/60 是 Phase C 回测后的经验折中，不是理论最优；修改 EQUITY_WEIGHT 后需重跑回测/验收。）
"""
from __future__ import annotations

import contextlib
import math
import re
import sqlite3
import threading
import time
from typing import Any

import pandas as pd

from domains.facts import store as analytics_repo
from domains.marketdata.sources import realtime
from domains.shared.config import RAW_PRICE_FALLBACK

BREADTH_THRESHOLD = 0.30
CORR_CAP = 0.80
# 防御期配置：40% 动态权益 + 60% 国债。
# 依据：Phase C 同一动态 top3 下，40/60 的全区间/训练期 MDD 最好（约 -19.2% / -17.4%），
# 收益低于 60/40 与 80/20；这是“回撤优先”的经验选择，不是理论最优。
# 若要调整，只改这里，然后重跑防御参数 overlay 回测与前端验收，不能直接上线。
EQUITY_WEIGHT = 0.40
TREASURY_CODE = "511010"
# 防御相对流动性（v6）：单只取 20 日成交额中位数，当日门槛取防御候选池的截面中位数；
# 0.005 亿（500,000 元）是 25 万子仓位、3 天退出、10% 参与、50% 压力折扣的 2 倍安全缓冲。
LIQUIDITY_AMOUNT_WINDOW = 20
LIQUIDITY_QUANTILE = 0.50
LIQUIDITY_MIN_AMOUNT = 500_000.0

BAD = re.compile(r"港|海外|QDII|纳斯达克|标普|恒生|日经|德国|法国|亚太|东南亚|黄金|国债|债")
BROAD = re.compile(r"沪深300|中证500|中证1000|中证2000|上证50|中证800|全指|A500|MSCI|中证A")
THEME_PATTERNS = [
    ("金融", re.compile(r"银行|证券|保险|金融")),
    ("红利", re.compile(r"红利|低波")),
    ("公用绿电", re.compile(r"电力|公用|绿电|环保")),
    ("医药", re.compile(r"医药|医疗|生物")),
    ("消费", re.compile(r"消费|食品|白酒|家电")),
    ("科技成长", re.compile(r"科技|人工智能|AI|半导体|芯片|计算机|通信|电子|软件|创业板|科创")),
    ("军工", re.compile(r"军工|国防")),
    ("周期", re.compile(r"有色|煤炭|钢铁|化工|建材|地产|基建")),
]


def _theme(name: str | None) -> str:
    text = name or ""
    for label, pattern in THEME_PATTERNS:
        if pattern.search(text):
            return label
    return "其他"


def _breadth(
    close: pd.DataFrame,
    ma60: pd.DataFrame,
    codes: set[str],
    has_bar: pd.DataFrame | None = None,
) -> pd.Series:
    """市场广度只统计权益候选；国债 511010 只用于防御组合，不能进 breadth60 分母。"""
    columns = [code for code in close.columns if code in codes]
    valid = ma60[columns].notna()
    if has_bar is not None:
        valid = valid & has_bar[columns].astype(bool)
    return ((close[columns] > ma60[columns]) & valid).sum(axis=1) / valid.sum(axis=1).replace(0, math.nan)


def _z(series: pd.Series) -> pd.Series:
    n = int(series.notna().sum())
    if n < 2:
        return pd.Series(0.0, index=series.index)
    return ((series.rank() / (n + 1) - 0.5) * 2).fillna(0.0)


def _max_corr_with(
    history: pd.DataFrame, code: str, selected: list[str]
) -> tuple[float, str | None]:
    """与已选标的的最大正相关及对应代码；负相关是分散，不应按“重复”跳过。"""
    best_value = 0.0
    best_code: str | None = None
    for other in selected:
        pair = history[[code, other]].dropna()
        if len(pair) < 60:
            continue
        value = float(pair[code].corr(pair[other]))
        if math.isfinite(value) and value > best_value:
            best_value = value
            best_code = other
    return best_value, best_code


def _weights(codes: list[str], vols: dict[str, float]) -> dict[str, float]:
    if not codes:
        return {}
    raw = {c: 1.0 / max(vols.get(c, 0.30), 1e-6) for c in codes}
    total = sum(raw.values())
    w = {c: EQUITY_WEIGHT * raw[c] / total for c in codes}
    # 单票不超过动态权益的 50%（总组合 30%），超出部分均摊给其余标的。
    cap = EQUITY_WEIGHT * 0.50
    for _ in range(4):
        excess = sum(max(0.0, x - cap) for x in w.values())
        if excess <= 1e-12:
            break
        free = [c for c in codes if w[c] < cap - 1e-12]
        for c in codes:
            w[c] = min(w[c], cap)
        if not free:
            break
        for c in free:
            w[c] += excess / len(free)
    out = {c: round(x, 6) for c, x in w.items()}
    # 6 位小数舍入可能留下 1e-6 的残差；把它归到最大权重，避免国债出现
    # 60.0001% 这种伪调仓。若最大权重已顶到单票上限，则残差留给国债。
    residual = round(EQUITY_WEIGHT - sum(out.values()), 6)
    if residual:
        code = max(out, key=out.get)
        if out[code] + residual <= cap + 1e-12:
            out[code] = round(out[code] + residual, 6)
    return out


def _empty_build(latest: str | None, with_ma60: bool, reason: str) -> dict[str, Any]:
    """行情不足/标的不存在时的安全空结果：100% 国债，不伪造候选。"""
    return {
        "as_of": latest,
        "risk": False,
        "breadth60": None,
        "threshold": BREADTH_THRESHOLD,
        "entry": "(breadth60 < 30% 且沪深300 < MA250)",
        "exit": "(breadth60 >= 30% 或沪深300 >= MA250)",
        "hs300_below_ma250": False,
        "corr_cap": CORR_CAP,
        "equity_weight": EQUITY_WEIGHT,
        "treasury": {"code": TREASURY_CODE, "name": "国债ETF国泰", "weight": 1.0},
        "picks": [],
        "candidate_count": 0,
        "ranking": [],
        "ma60_filter": with_ma60,
        "ma60_above": 0,
        "note": reason,
    }


def _liquidity_cutoff(values: list[float], quantile: float) -> float:
    """候选成交额分位（0=最小，0.5=较低一侧中位数，1=最大）。"""
    ordered = sorted(values)
    if not ordered:
        return 0.0
    index = min(len(ordered) - 1, max(0, int((len(ordered) - 1) * quantile)))
    return ordered[index]


def build_at(
    conn: sqlite3.Connection,
    as_of: str | None = None,
    with_ma60: bool = False,
    min_amount: float = LIQUIDITY_MIN_AMOUNT,
    amount_window: int = LIQUIDITY_AMOUNT_WINDOW,
    liquidity_quantile: float | None = LIQUIDITY_QUANTILE,
) -> dict[str, Any]:
    """按指定日期重建防御篮子；只使用 <= as_of 的数据。

    候选必须在 as_of 当天有真实 K 线；ffill 出的停牌/退市陈旧收盘不参与候选和 breadth。
    with_ma60=True 时，评分仍用全部通过硬底线的候选，只在选 top3 时跳过
    自身收盘价低于 MA60 的标的（不改变其他标的的分数）。
    min_amount/amount_window 供资金量敏感的流动性研究使用；默认按 v6 相对口径：
    单只 20 日成交额中位数，防御候选池截面中位数（liquidity_quantile）与
    资金容量下限 min_amount 取高。传 liquidity_quantile=None 可退回固定绝对门槛。
    """
    max_date = conn.execute("SELECT MAX(date) FROM etf_daily").fetchone()[0]
    if not max_date:
        return _empty_build(None, with_ma60, "暂无行情")
    latest_ts = min(pd.Timestamp(str(as_of)[:10]) if as_of else pd.Timestamp(max_date), pd.Timestamp(max_date))
    latest = latest_ts.strftime("%Y-%m-%d")
    meta = pd.read_sql("SELECT code, name, fund_type FROM etfs", conn)
    equity = meta[meta.fund_type == "指数型-股票"].copy()
    equity = equity[~equity.name.fillna("").str.contains(BAD)]
    all_codes = set(equity.code)

    start = (latest_ts - pd.Timedelta(days=260)).strftime("%Y-%m-%d")
    raw = pd.read_sql(
        "SELECT code, date, close, raw_close, volume FROM etf_daily "
        "WHERE date >= ? AND date <= ? AND close > 0 AND volume IS NOT NULL",
        conn,
        params=(start, latest),
    )
    if raw.empty:
        return _empty_build(latest, with_ma60, "行情不足")
    raw["date"] = pd.to_datetime(raw.date)
    raw = raw[raw.code.isin(all_codes | {TREASURY_CODE})]
    if raw.empty:
        return _empty_build(latest, with_ma60, "行情不足")
    close = raw.pivot(index="date", columns="code", values="close").sort_index().ffill()
    if close.empty or latest_ts not in close.index:
        return _empty_build(latest, with_ma60, "行情不足")
    bar_mask = (
        raw.assign(_bar=1)
        .pivot(index="date", columns="code", values="_bar")
        .sort_index()
        .reindex(index=close.index, columns=close.columns)
        .fillna(0)
        .astype(bool)
    )
    # 成交额用未复权收盘；qfq close 仍用于收益/MA。窗口内 all-or-none, 缺 raw 的 code
    # 整段回退 qfq（迁移期），避免逐 bar 混基。
    raw_close_series = pd.to_numeric(raw["raw_close"], errors="coerce")
    close_series = pd.to_numeric(raw["close"], errors="coerce")
    if RAW_PRICE_FALLBACK:
        missing_codes = set(raw.loc[raw_close_series.isna(), "code"])
        amount_close = raw_close_series.where(~raw["code"].isin(missing_codes), close_series)
    else:
        amount_close = raw_close_series
    raw["amount_close"] = amount_close
    amount_price = raw.pivot(index="date", columns="code", values="amount_close").sort_index().ffill()
    amount = raw.pivot(index="date", columns="code", values="volume").sort_index().ffill() * amount_price * 100
    returns = close.pct_change(fill_method=None)

    ma60 = close.rolling(60).mean()
    breadth = _breadth(close, ma60, all_codes, bar_mask)
    breadth_now = float(breadth.get(latest_ts, math.nan))
    index = pd.read_sql(
        "SELECT date, close FROM index_daily WHERE code = '000300' AND date >= '2013-01-01' ORDER BY date",
        conn,
    )
    index["date"] = pd.to_datetime(index.date)
    hs = index.set_index("date").close.sort_index()
    hs_ma250 = hs.rolling(250).mean()
    hs_close = hs.get(latest_ts)
    hs_ma = hs_ma250.get(latest_ts, math.nan)
    hs300_below = bool(pd.notna(hs_close) and pd.notna(hs_ma) and float(hs_close) < float(hs_ma))
    # 市场状态以 fact_macro_daily 为唯一事实源；防御模块只在缺 L2 快照时回退自算。
    macro = analytics_repo.get_macro(conn, latest)
    if macro is None:
        row = conn.execute(
            "SELECT * FROM fact_macro_daily WHERE signal_date<=? ORDER BY signal_date DESC LIMIT 1",
            (latest,),
        ).fetchone()
        macro = dict(row) if row else None
    if macro:
        if macro.get("breadth60") is not None:
            breadth_now = float(macro["breadth60"])
        hs300_below = bool(macro.get("hs300_below_ma250"))
        risk = bool(macro.get("risk_condition"))
    else:
        risk = bool(math.isfinite(breadth_now) and breadth_now < BREADTH_THRESHOLD and hs300_below)

    market = pd.read_sql(
        "SELECT date, close FROM index_daily WHERE code = '000300' AND date >= ? AND date <= ? ORDER BY date",
        conn,
        params=(start, latest),
    )
    market["date"] = pd.to_datetime(market.date)
    market = market.set_index("date").close.sort_index().pct_change(fill_method=None).dropna()
    hist = returns.loc[: latest_ts].tail(61)
    common = hist.index.intersection(market.index)
    hist = hist.loc[common]
    market = market.loc[common]
    mkt = market.iloc[1:]
    latest_codes = set(raw.loc[raw["date"] == latest_ts, "code"])

    candidates: list[dict[str, Any]] = []
    for code in hist.columns:
        if code == TREASURY_CODE or code not in all_codes:
            continue
        if code not in latest_codes:
            # 停牌/退市没有 as_of 当天真实 K 线，不能用陈旧收盘进入防御候选。
            continue
        rr = hist[code].iloc[1:].dropna()
        idx = rr.index.intersection(mkt.dropna().index)
        rr, mm = rr.loc[idx], mkt.loc[idx]
        dn = mm < 0
        if len(rr) < 50 or int(dn.sum()) < 8:
            continue
        down_mean = float(mm[dn].mean())
        if down_mean == 0:
            continue
        down_capture = float(rr[dn].mean() / down_mean)
        down_excess = float((rr[dn] - mm[dn]).mean())
        var = float(mm.var())
        beta = float(rr.cov(mm) / var) if var > 0 else math.nan
        vol = float(rr.std() * math.sqrt(252))
        dd = float(close.at[latest_ts, code] / close[code].loc[: latest_ts].tail(120).max() - 1)
        if amount_window > 1:
            series = amount[code].loc[:latest_ts].tail(amount_window).dropna()
            liq = float(series.median()) if not series.empty else math.nan
        else:
            liq = float(amount.at[latest_ts, code])
        valid_close = close[code].loc[: latest_ts].dropna()
        last_pct = (
            float(valid_close.iloc[-1] / valid_close.iloc[-2] - 1)
            if len(valid_close) >= 2 and valid_close.iloc[-2]
            else None
        )
        if not all(math.isfinite(x) for x in (down_capture, down_excess, beta, vol, dd, liq)):
            continue
        if down_capture >= 1.0 or beta >= 1.0:
            continue
        ma = ma60.at[latest_ts, code] if code in ma60.columns else math.nan
        ma60_ok = bool(
            pd.notna(ma)
            and pd.notna(close.at[latest_ts, code])
            and float(close.at[latest_ts, code]) >= float(ma)
        )
        candidates.append(
            {
                "code": code,
                "name": meta.set_index("code").name.get(code),
                "theme": _theme(meta.set_index("code").name.get(code)),
                "last_pct": round(last_pct, 6) if last_pct is not None else None,
                "down_capture": round(down_capture, 4),
                "down_excess": round(down_excess, 5),
                "beta": round(beta, 3),
                "vol": round(vol, 4),
                "dd120": round(dd, 4),
                "amount_yi": round(liq / 1e8, 2),
                "ma60_ok": ma60_ok,
                "liq_value": liq,
            }
        )
    cutoff = float(min_amount)
    if liquidity_quantile is not None and candidates:
        cutoff = max(cutoff, _liquidity_cutoff([float(c["liq_value"]) for c in candidates], liquidity_quantile))
    if cutoff > 0:
        candidates = [c for c in candidates if float(c["liq_value"]) >= cutoff]
    for candidate in candidates:
        candidate.pop("liq_value", None)
    frame = pd.DataFrame(candidates).set_index("code") if candidates else pd.DataFrame()
    if frame.empty:
        picks: list[dict[str, Any]] = []
        vol_map: dict[str, float] = {}
        corr_values: dict[str, float] = {}
        corr_with_values: dict[str, str | None] = {}
        ranking: list[dict[str, Any]] = []
    else:
        frame["z_down_capture"] = _z(-frame["down_capture"])
        frame["z_down_excess"] = _z(frame["down_excess"])
        frame["z_beta"] = _z(-frame["beta"])
        frame["z_vol"] = _z(-frame["vol"])
        frame["z_dd120"] = _z(frame["dd120"])
        frame["score"] = (
            frame["z_down_capture"]
            + frame["z_down_excess"]
            + frame["z_beta"]
            + frame["z_vol"]
            + frame["z_dd120"]
        ) / 5
        frame = frame.sort_values("score", ascending=False)
        history = returns.loc[: latest_ts].tail(120)
        selected: list[str] = []
        corr_values: dict[str, float] = {}
        corr_with_values: dict[str, str | None] = {}
        ranking: list[dict[str, Any]] = []
        for code in frame.index:
            corr, corr_with = _max_corr_with(history, code, selected) if selected else (0.0, None)
            row = frame.loc[code]
            if with_ma60 and not bool(row["ma60_ok"]):
                status, status_kind = "MA60 水下", "ma60_below"
            elif len(selected) >= 3:
                status, status_kind = "top3 已满", "top3_full"
            elif not selected or corr <= CORR_CAP:
                selected.append(code)
                corr_values[code] = round(float(corr), 3)
                corr_with_values[code] = corr_with
                status, status_kind = "入选", "selected"
            else:
                status, status_kind = f"相关性 {corr:.2f} > {CORR_CAP:.2f}", "corr"
            ranking.append(
                {
                    "rank": len(ranking) + 1,
                    "code": code,
                    "name": row["name"],
                    "theme": row["theme"],
                    "last_pct": row["last_pct"],
                    "score": round(float(row["score"]), 4),
                    "score_parts": {
                        "down_capture": round(float(row["z_down_capture"]), 4),
                        "down_excess": round(float(row["z_down_excess"]), 4),
                        "beta": round(float(row["z_beta"]), 4),
                        "vol": round(float(row["z_vol"]), 4),
                        "dd120": round(float(row["z_dd120"]), 4),
                    },
                    "down_capture": row["down_capture"],
                    "down_excess": row["down_excess"],
                    "beta": row["beta"],
                    "vol": row["vol"],
                    "dd120": row["dd120"],
                    "amount_yi": row["amount_yi"],
                    "ma60_ok": bool(row["ma60_ok"]),
                    "corr_max": round(float(corr), 3),
                    "corr_with": corr_with,
                    "selected": code in selected,
                    "status": status,
                    "status_kind": status_kind,
                }
            )
        vol_map = {c: float(frame.loc[c, "vol"]) for c in selected}
        weights = _weights(selected, vol_map)
        picks = [
            {
                **frame.loc[c].to_dict(),
                "code": c,
                "name": frame.loc[c, "name"],
                "score": round(float(frame.loc[c, "score"]), 4),
                "weight": weights.get(c, 0.0),
                "corr_max": corr_values.get(c, 0.0),
                "corr_with": corr_with_values.get(c),
            }
            for c in selected
        ]
    treasury = {"code": TREASURY_CODE, "name": "国债ETF国泰", "weight": round(1 - sum(p["weight"] for p in picks), 6)}
    return {
        "as_of": latest,
        "risk": risk,
        "breadth60": round(breadth_now, 4) if math.isfinite(breadth_now) else None,
        "threshold": BREADTH_THRESHOLD,
        "entry": "(breadth60 < 30% 且沪深300 < MA250)",
        "exit": "(breadth60 >= 30% 或沪深300 >= MA250)",
        "hs300_below_ma250": hs300_below,
        "corr_cap": CORR_CAP,
        "equity_weight": EQUITY_WEIGHT,
        "treasury": treasury,
        "picks": picks,
        "candidate_count": len(candidates),
        "liquidity_cutoff_yi": round(cutoff / 1e8, 4) if cutoff else None,
        "ma60_filter": with_ma60,
        "ma60_above": int(frame["ma60_ok"].sum()) if not frame.empty else 0,
        "ranking": ranking,
        "note": (
            "防御篮子计算（预览与 live 策略共用），不自动交易；40% 动态权益 + 60% 国债（回测经验参数），"
            "相关性 <= 0.8；防御条件为 breadth60<30% 且沪深300<MA250；MA60 水下标的只在评分后跳过。"
        ),
    }


# 权重差小于该阈值视为同一仓位：反波动权重每轮都会小幅漂移，不能都算减仓。
ROUND_WEIGHT_EPS = 1e-4


def round_actions(
    picks: list[dict[str, Any]],
    holdings: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """本轮换仓清单：目标篮子 vs 账本持仓，按成员和权重差区分 买/卖/减仓/持有。

    国债是固定底仓（60%），不参与买卖判断；权重均为组合口径（含 40/60）。
    """
    prev = {
        str(h["code"]): float(h.get("weight") or 0.0)
        for h in holdings or []
        if str(h["code"]) != TREASURY_CODE
    }
    prev_name = {str(h["code"]): h.get("name") for h in holdings or []}
    groups: dict[str, list[dict[str, Any]]] = {"buy": [], "sell": [], "trim": [], "hold": []}
    target: set[str] = set()
    for pick in picks or []:
        code = str(pick["code"])
        target.add(code)
        weight = round(float(pick.get("weight") or 0.0), 6)
        item = {
            "code": code,
            "name": pick.get("name"),
            "weight": weight,
            "prev_weight": round(prev[code], 6) if code in prev else None,
            "target_weight": weight,
        }
        if code not in prev:
            groups["buy"].append(item)
        elif abs(prev[code] - weight) > ROUND_WEIGHT_EPS:
            groups["trim"].append(item)
        else:
            groups["hold"].append(item)
    for code, weight in prev.items():
        if code in target:
            continue
        groups["sell"].append(
            {
                "code": code,
                "name": prev_name.get(code),
                "weight": None,
                "prev_weight": round(weight, 6),
                "target_weight": 0.0,
            }
        )
    groups["buy"].sort(key=lambda r: -(r["weight"] or 0.0))
    groups["trim"].sort(key=lambda r: -(r["weight"] or 0.0))
    groups["hold"].sort(key=lambda r: -(r["weight"] or 0.0))
    groups["sell"].sort(key=lambda r: -(r["prev_weight"] or 0.0))
    return groups



def build(conn: sqlite3.Connection) -> dict[str, Any]:
    """最新日期的防御预览；live 策略与预览共用 build_at，默认启用 MA60 过滤。"""
    latest = conn.execute("SELECT MAX(date) FROM etf_daily").fetchone()[0]
    if not latest:
        return {"as_of": None, "risk": False, "picks": [], "reason": "暂无行情"}
    return build_at(conn, latest, with_ma60=True)


def build_history(conn: sqlite3.Connection) -> dict[str, Any]:
    """breadth60 的历史序列，供走势图标记动态防御区间。"""
    meta = pd.read_sql("SELECT code, name, fund_type FROM etfs", conn)
    equity = meta[meta.fund_type == "指数型-股票"].copy()
    equity = equity[~equity.name.fillna("").str.contains(BAD)]
    codes = set(equity.code)
    raw = pd.read_sql(
        "SELECT code, date, close FROM etf_daily WHERE date >= '2013-01-01' AND close > 0",
        conn,
    )
    if raw.empty:
        return {"points": []}
    raw["date"] = pd.to_datetime(raw.date)
    raw = raw[raw.code.isin(codes)]
    close = raw.pivot(index="date", columns="code", values="close").sort_index().ffill()
    bar_mask = (
        raw.assign(_bar=1)
        .pivot(index="date", columns="code", values="_bar")
        .sort_index()
        .reindex(index=close.index, columns=close.columns)
        .fillna(0)
        .astype(bool)
    )
    ma60 = close.rolling(60).mean()
    valid = ma60.notna() & bar_mask
    breadth = ((close > ma60) & valid).sum(axis=1) / valid.sum(axis=1).replace(0, math.nan)
    index = pd.read_sql(
        "SELECT date, close FROM index_daily WHERE code = '000300' AND date >= '2013-01-01' ORDER BY date",
        conn,
    )
    index["date"] = pd.to_datetime(index.date)
    hs = index.set_index("date").close.sort_index()
    hs_ma250 = hs.rolling(250).mean()
    breadth = breadth.dropna()
    breadth = breadth[breadth.index >= pd.Timestamp("2015-01-01")]
    node_rows = pd.read_sql(
        "SELECT signal_date FROM fitted_core_summary WHERE signal_date >= '2015-01-01' ORDER BY signal_date",
        conn,
    )
    node_dates = {pd.Timestamp(x) for x in node_rows.signal_date}
    active = False
    points = []
    for day, value in breadth.items():
        held_defense = active
        below = bool(hs.get(day, math.nan) < hs_ma250.get(day, math.nan))
        risk = bool(value < BREADTH_THRESHOLD and below)
        # 收盘触发：触发后锁到下一个调仓日；历史图用 active 标记“防御持有”，
        # 事件曲线从下一交易日才计防御收益。
        if day in node_dates:
            if active and not risk:
                active = False
            elif not active and risk:
                active = True
        elif not active and risk:
            active = True
        points.append(
            {
                "date": day.strftime("%Y-%m-%d"),
                "breadth60": round(float(value), 4),
                "risk": risk,
                "active": held_defense,
            }
        )
    return {"points": points}


_BUILD_CACHE: dict[str, Any] = {}
_PREV_CACHE: dict[tuple[str, tuple[Any, ...]], tuple[float, dict[str, Any]]] = {}
_BUILD_LOCK = threading.Lock()
_PREV_LOCK = threading.Lock()
_WARM_LOCK = threading.Lock()
_WARMING = False
_BUILD_TTL_SEC = 60
_IDLE_TTL_SEC = 6 * 3600


def _cache_ttl() -> int:
    """盘中价格会变，60 秒；收盘后数据固定，缓存到下一根日 K。"""
    return _BUILD_TTL_SEC if realtime.is_trading_time() else _IDLE_TTL_SEC


def _data_key(conn: sqlite3.Connection) -> tuple[Any, ...]:
    """缓存指纹: 只看最新日期会把“盘中先落 10 根、收盘补到 1700 根”当成同一份数据。

    收盘链把当天 K 线补全后，行数变化必须让缓存失效；份额和宏观日期一起进指纹，
    避免 T+1 份额/宏观事实到达后仍复用旧篮子。
    """
    row = conn.execute(
        "SELECT (SELECT MAX(date) FROM etf_daily),"
        " (SELECT COUNT(*) FROM etf_daily WHERE date=(SELECT MAX(date) FROM etf_daily)),"
        " (SELECT MAX(signal_date) FROM fact_macro_daily),"
        " (SELECT MAX(date) FROM etf_shares),"
        " (SELECT COUNT(*) FROM etf_shares WHERE date=(SELECT MAX(date) FROM etf_shares)),"
        " (SELECT value FROM app_meta WHERE key='qfq_revision')"
    ).fetchone()
    return tuple(row) if row else (None, 0, None, None, 0, None)


def clear_cache() -> None:
    """链结束后强制丢弃 API 进程里的防御篮子缓存，下一请求按新数据重建。"""
    with _BUILD_LOCK:
        _BUILD_CACHE.clear()
    with _PREV_LOCK:
        _PREV_CACHE.clear()


def cached_preview(conn: sqlite3.Connection) -> dict[str, Any] | None:
    """只读缓存，不触发计算：给 /overview 这类不应被防御 build 拖慢的接口用。"""
    key = _data_key(conn)
    hit = _BUILD_CACHE.get("value")
    if hit and hit[0] == key and time.monotonic() - hit[1] < _cache_ttl():
        return hit[2]
    return None


def warm_async() -> None:
    """后台预热防御篮子，避免用户第一次打开页面等一次 10 秒的全量计算。"""
    global _WARMING
    with _WARM_LOCK:
        if _WARMING:
            return
        _WARMING = True

    def work() -> None:
        global _WARMING
        try:
            from domains.shared.db import get_conn

            conn = get_conn()
            build_cached(conn)
            with contextlib.suppress(Exception):  # 昨日对比失败不影响最新篮子预热
                warm_previous(conn)
        except Exception:  # noqa: BLE001 - 预热失败留给请求按需计算
            pass
        finally:
            with _WARM_LOCK:
                _WARMING = False

    threading.Thread(target=work, name="defense-warm", daemon=True).start()


def _previous_trading_day(conn: sqlite3.Connection, day: str) -> str | None:
    row = conn.execute(
        "SELECT date FROM trade_calendar WHERE date < ? ORDER BY date DESC LIMIT 1",
        (day,),
    ).fetchone()
    return row["date"] if row else None


def build_at_cached(conn: sqlite3.Connection, as_of: str, **kwargs: Any) -> dict[str, Any]:
    """按日期缓存历史防御篮子；今日 vs 昨日的对比每天只算一次。"""
    key = (str(as_of)[:10], _data_key(conn))
    now = time.monotonic()
    with _PREV_LOCK:
        hit = _PREV_CACHE.get(key)
        if hit and now - hit[0] < _IDLE_TTL_SEC:
            return hit[1]
        result = build_at(conn, str(as_of)[:10], **kwargs)
        _PREV_CACHE[key] = (time.monotonic(), result)
        while len(_PREV_CACHE) > 3:
            _PREV_CACHE.pop(next(iter(_PREV_CACHE)))
        return result


def warm_previous(conn: sqlite3.Connection) -> None:
    """预热前一交易日的防御篮子，避免第一次打开页面时多等一次全量计算。"""
    latest = conn.execute("SELECT MAX(date) FROM etf_daily").fetchone()[0]
    prev = _previous_trading_day(conn, latest) if latest else None
    if prev:
        build_at_cached(conn, prev, with_ma60=True)


def build_cached(conn: sqlite3.Connection) -> dict[str, Any]:
    """API 高频调用缓存：盘中 60 秒、收盘后 6 小时复用同一最新行情日的计算。

    single-flight：持有锁完成计算，避免多个页面同时 miss 后并发跑 5 份防御 build，
    把线程池/CPU 打满，连 /health 都排队。缓存只影响读路径，不改变 build 的回测/CLI 行为。
    """
    key = _data_key(conn)
    now = time.monotonic()
    with _BUILD_LOCK:
        hit = _BUILD_CACHE.get("value")
        if hit and hit[0] == key and now - hit[1] < _cache_ttl():
            return hit[2]
        result = build(conn)
        _BUILD_CACHE["value"] = (key, time.monotonic(), result)
        return result
