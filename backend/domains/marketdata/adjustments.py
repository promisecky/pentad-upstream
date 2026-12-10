"""ETF 公司行为/前复权事件的纯计算。

前复权价格是"从今天往过去看"的移动序列: 每次分红/折算都会改变除权日之前
的全部历史。腾讯对现金分红采用加性调整(qfq = raw - D), 对份额拆分采用乘性
调整(qfq = raw / ratio), 混合事件是两者的仿射组合:

    qfq_before_ex = factor * qfq_stored + offset

本模块只做纯函数, 不 import SQLite/FastAPI/网络; 读写由 repositories/adjustments
和 pipelines 负责。事件只作用于 date < ex_date 的行, raw/volume 永远不动。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

# 价格保留 3 位小数, 容差要覆盖舍入噪声; 单日毛刺不能当成事件。
ABS_TOL = 0.002
REL_TOL = 0.0005
MIN_EVENT_MOVE = 0.001
MIN_PRE_BARS = 2
MIN_POST_BARS = 2
SPLIT_MIN_STEP = 0.15
MAX_CASH_OFFSET_RATIO = 0.15
MAX_DAILY_MOVE = 0.30


@dataclass(frozen=True)
class InferredEvent:
    ex_date: str
    factor: float
    offset: float
    kind: str
    pre_samples: int
    post_samples: int
    residual: float


def affine_fit(pairs: Sequence[tuple[float, float]]) -> tuple[float, float, float]:
    """最小二乘拟合 y = factor*x + offset, 返回 (factor, offset, 最大绝对残差)。"""
    if len(pairs) < 2:
        raise ValueError("affine_fit requires at least 2 pairs")
    xs = [float(x) for x, _ in pairs]
    ys = [float(y) for _, y in pairs]
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    var_x = sum((x - mx) ** 2 for x in xs)
    # 价格完全不动时无法识别斜率; 按加性平移处理。
    factor = (
        1.0
        if var_x <= 1e-12
        else sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / var_x
    )
    offset = my - factor * mx
    residual = max(abs(y - (factor * x + offset)) for x, y in zip(xs, ys))
    return factor, offset, residual


def _tol(price: float) -> float:
    return max(ABS_TOL, REL_TOL * abs(price))


def transform_is_identity(factor: float, offset: float, *, atol: float = ABS_TOL) -> bool:
    return abs(factor - 1.0) <= REL_TOL and abs(offset) <= atol


def classify_event(factor: float, offset: float, ref_price: float) -> str:
    """把仿射变换归类为现金分红/拆分/混合。"""
    factor_changed = abs(factor - 1.0) > MIN_EVENT_MOVE
    offset_changed = abs(offset) > max(ABS_TOL, abs(ref_price) * MIN_EVENT_MOVE)
    if factor_changed and offset_changed:
        return "mixed"
    if factor_changed:
        return "share_split"
    if offset_changed:
        return "cash_dividend"
    return "unknown"


def apply_transform_to_bar(bar: Mapping[str, Any], factor: float, offset: float) -> dict[str, Any]:
    """复制一根 OHLC bar 并套用仿射变换; volume/raw_close/date 不变。"""
    out = dict(bar)
    for key in ("open", "close", "high", "low"):
        value = out.get(key)
        if value is not None:
            out[key] = float(value) * factor + offset
    return out


def _aligned_pairs(
    source_bars: Sequence[Mapping[str, Any]],
    stored_bars: Sequence[Mapping[str, Any]],
) -> list[tuple[str, float, float]]:
    source = {str(b["date"]): float(b["close"]) for b in source_bars if b.get("close") is not None}
    stored = {str(b["date"]): float(b["close"]) for b in stored_bars if b.get("close") is not None}
    return [(date, stored[date], source[date]) for date in sorted(set(source) & set(stored))]


def infer_overlap_event(
    source_bars: Sequence[Mapping[str, Any]],
    stored_bars: Sequence[Mapping[str, Any]],
    *,
    min_pre: int = MIN_PRE_BARS,
    min_post: int = MIN_POST_BARS,
) -> InferredEvent | None:
    """从"源 qfq vs 本地 qfq"的重叠窗口推断最近一次除权事件。

    源数据是最新复权基准, 本地是旧基准。最近的一段日期应完全相同(identity),
    往前一段应满足同一个仿射变换。只接受最近一次事件; 多段/样本不足/单日毛刺
    返回 None, 交给全量修复处理。
    """
    pairs = _aligned_pairs(source_bars, stored_bars)
    if len(pairs) < min_pre + min_post:
        return None
    same = [abs(src - old) <= _tol(old) for _, old, src in pairs]
    tail_start = len(pairs)
    while tail_start > 0 and same[tail_start - 1]:
        tail_start -= 1
    post = len(pairs) - tail_start
    if post < min_post or tail_start < min_pre:
        return None
    pre_pairs = [(old, src) for _, old, src in pairs[:tail_start]]
    factor, offset, residual = affine_fit(pre_pairs)
    ref_price = sum(old for _, old, _ in pairs[:tail_start]) / tail_start
    if residual > max(ABS_TOL, REL_TOL * max(abs(ref_price), 1e-9)):
        return None
    if transform_is_identity(factor, offset, atol=max(ABS_TOL, 0.002 * abs(ref_price))):
        return None
    if abs(factor - 1.0) > SPLIT_MIN_STEP and abs(offset) > abs(ref_price) * MAX_CASH_OFFSET_RATIO:
        return None
    if abs(offset) > abs(ref_price) * MAX_CASH_OFFSET_RATIO and abs(factor - 1.0) > MIN_EVENT_MOVE:
        return None
    ex_date = pairs[tail_start][0]
    return InferredEvent(
        ex_date=ex_date,
        factor=factor,
        offset=offset,
        kind=classify_event(factor, offset, ref_price),
        pre_samples=tail_start,
        post_samples=post,
        residual=residual,
    )


def _run_segments(
    pairs: Sequence[tuple[str, float, float]],
) -> list[list[tuple[str, float, float]]]:
    """按 (qfq-raw 的差, qfq/raw 的比) 的稳定区间切段; 过短段并入相邻段。"""
    if not pairs:
        return []
    segments: list[list[tuple[str, float, float]]] = []
    current: list[tuple[str, float, float]] = []
    base_d = pairs[0][2] - pairs[0][1]
    base_r = pairs[0][2] / pairs[0][1] if pairs[0][1] else 1.0
    for item in pairs:
        _, raw, qfq = item
        d = qfq - raw
        r = qfq / raw if raw else 1.0
        if current and (abs(d - base_d) > max(ABS_TOL, 0.001 * abs(raw)) or abs(r - base_r) > 0.001):
            segments.append(current)
            current = []
            base_d, base_r = d, r
        current.append(item)
    if current:
        segments.append(current)
    # 单根/两根噪声段并入前一段, 避免把毛刺当事件。
    merged: list[list[tuple[str, float, float]]] = []
    for seg in segments:
        if merged and len(seg) < 2:
            merged[-1].extend(seg)
        else:
            merged.append(seg)
    return merged


def derive_events_from_raw_qfq(
    raw_by_date: Mapping[str, float],
    qfq_by_date: Mapping[str, float],
) -> list[InferredEvent]:
    """一次性修复时, 从 raw/qfq 的稳定分段推导历史事件(用于审计/记录)。"""
    dates = sorted(set(raw_by_date) & set(qfq_by_date))
    pairs = [
        (date, float(raw_by_date[date]), float(qfq_by_date[date]))
        for date in dates
        if raw_by_date[date] and qfq_by_date[date]
    ]
    segments = _run_segments(pairs)
    if len(segments) < 2:
        return []
    events: list[InferredEvent] = []
    for post, pre in zip(segments[1:], segments[:-1]):
        if len(pre) < 2 or len(post) < 2:
            continue
        pre_fit = affine_fit([(raw, qfq) for _, raw, qfq in pre])
        post_fit = affine_fit([(raw, qfq) for _, raw, qfq in post])
        a_pre, b_pre, _ = pre_fit
        a_post, b_post, _ = post_fit
        if abs(a_post) <= 1e-12:
            continue
        factor = a_pre / a_post
        offset = b_pre - factor * b_post
        ref_price = sum(raw for _, raw, _ in pre) / len(pre)
        if transform_is_identity(factor, offset, atol=max(ABS_TOL, 0.002 * abs(ref_price))):
            continue
        events.append(
            InferredEvent(
                ex_date=post[0][0],
                factor=factor,
                offset=offset,
                kind=classify_event(factor, offset, ref_price),
                pre_samples=len(pre),
                post_samples=len(post),
                residual=max(pre_fit[2], post_fit[2]),
            )
        )
    return events


def qfq_asof_bars(
    bars: Sequence[Mapping[str, Any]],
    events: Sequence[Mapping[str, Any]],
    signal_date: str,
) -> list[dict[str, Any]]:
    """把最新 qfq 序列还原成 signal_date 时点的 qfq (可选审计路径)。

    对 ex_date > signal_date 的事件, 其变换在 signal_date 时尚未发生, 需要逆变换
    (new = factor*old + offset -> old = (new-offset)/factor)。
    """
    out = [dict(bar) for bar in bars if str(bar.get("date", "")) <= signal_date]
    future = sorted(
        [e for e in events if str(e.get("ex_date", "")) > signal_date],
        key=lambda e: str(e["ex_date"]),
        reverse=True,
    )
    for event in future:
        factor = float(event.get("factor", 1.0))
        offset = float(event.get("offset", 0.0))
        if abs(factor) <= 1e-12:
            continue
        for bar in out:
            for key in ("open", "close", "high", "low"):
                value = bar.get(key)
                if value is not None:
                    bar[key] = (float(value) - offset) / factor
    return out
