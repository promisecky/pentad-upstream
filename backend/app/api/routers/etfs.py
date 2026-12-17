"""清单、K 线与份额查询接口（只读）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.composition import get_application
from app.finance.calendar.api import get_api as get_calendar_api
from app.finance.marketdata.kline import aggregate
from app.finance.marketdata.kline import macd as macd_mod
from app.finance.marketdata.kline import states as state_mod
from app.finance.marketdata.repositories import categories as category_repo
from app.finance.marketdata.repositories import daily as daily_repo
from app.finance.marketdata.repositories import etfs as etf_repo
from app.finance.marketdata.repositories import shares as shares_repo
from app.finance.marketdata.sources import realtime

router = APIRouter(prefix="/api/etfs", tags=["etfs"])


class CategoryItemBody(BaseModel):
    code: str
    category: str
    note: Optional[str] = None  # noqa: UP045


class CategorySaveBody(BaseModel):
    items: list[CategoryItemBody]


class CategoryRuleBody(BaseModel):
    id: Optional[int] = None  # noqa: UP045
    priority: int = 100
    field: str = "name"
    match_type: str = "contains"
    pattern: str
    category: str
    enabled: bool = True
    note: Optional[str] = None  # noqa: UP045


# 周/月K与MACD预热都基于完整日线重采样, 只取最近窗口展示。
MAX_DAILY_ROWS = 6000
MAX_QUOTE_CODES = 100


def _all_bars(code: str) -> list[dict[str, Any]]:
    """日线原始数据 + 成交额/份额/AUM；供 K 线和 ETF 详情直接展示。

    成交额用未复权收盘（缺失时回退 qfq 并标注 amount_basis）；份额按发布日展示，
    AUM 用严格早于当日的最近一期份额（与策略 T-1 口径一致），避免份额折算日
    （份额先跳到新口径、未复权价次日才除权）把 AUM 放大整数倍。
    etf_share_scale 的折算/申赎结论随行返回，页面据此给份额跳变打标。
    """
    rows = daily_repo.history(code, MAX_DAILY_ROWS)
    if not rows:
        raise HTTPException(status_code=404, detail=f"{code} 无K线数据")
    share_rows = shares_repo.history(code, MAX_DAILY_ROWS)
    shares = {str(row["date"])[:10]: row["shares_yi"] for row in share_rows}
    events = {str(e["date"])[:10]: e for e in shares_repo.scale_events(code)}
    pointer = 0
    t1_shares: float | None = None
    for row in rows:
        day = str(row["date"])[:10]
        # T-1 份额：只越过严格早于当日的份额行。
        while pointer < len(share_rows) and str(share_rows[pointer]["date"])[:10] < day:
            t1_shares = share_rows[pointer]["shares_yi"]
            pointer += 1
        raw = row.get("raw_close")
        price = raw if raw is not None else row.get("close")
        row["amount_basis"] = "raw" if raw is not None else ("qfq_fallback" if price is not None else None)
        volume = row.get("volume")
        row["amount_yi"] = round(volume * price * 100 / 1e8, 6) if volume is not None and price else None
        row["shares_yi"] = shares.get(day)
        row["shares_t1_yi"] = t1_shares
        row["aum_yi"] = round(t1_shares * price, 6) if t1_shares is not None and price else None
        event = events.get(day)
        row["share_event"] = event["method"] if event else None
        row["share_ratio"] = round(float(event["ratio"]), 6) if event else None
    return rows


def _period_bars(rows: list[dict[str, Any]], period: str) -> list[dict[str, Any]]:
    return macd_mod.attach(aggregate.resample(rows, period))


@router.get("")
def list_etfs() -> list[dict]:
    """全量清单 + 每只标的 K线/份额覆盖状态。"""
    return etf_repo.list_with_coverage()


@router.get("/coverage")
def etf_coverage(
    status: str = Query(default="all", pattern="^(all|daily|noDaily|noShares|delisted)$"),
    q: Optional[str] = Query(default=None),  # noqa: UP045
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    sort_by: str = Query(default="code", pattern="^(code|daily_last|daily_rows|shares_rows)$"),
    sort_order: str = Query(default="asc", pattern="^(asc|desc)$"),
) -> dict[str, Any]:
    """ETF 原始数据分页读模型：后端完成搜索/状态筛选/排序/分页并返回全局统计。"""
    try:
        return etf_repo.list_coverage_page(
            status=status,
            q=q,
            page=page,
            page_size=page_size,
            sort_by=sort_by,
            sort_order=sort_order,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/categories")
def etf_categories(
    state: str = Query(default="all", pattern="^(all|unmarked|confirmed)$"),
    category: Optional[str] = Query(default=None),  # noqa: UP045
    q: Optional[str] = Query(default=None),  # noqa: UP045
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    """ETF 分类管理读模型：汇总 + 分类定义 + 规则 + 当前页行（含规则建议）。"""
    try:
        return category_repo.list_categories(
            state=state,
            category=category,
            q=q,
            page=page,
            page_size=page_size,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/categories")
def save_etf_categories(body: CategorySaveBody) -> dict[str, Any]:
    """人工确认/批量修改 ETF 分类；只写入确认表，不自动重算历史全天候。"""
    try:
        return get_application().etf_categories.save(
            [item.model_dump() for item in body.items]
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/categories/rules")
def save_etf_category_rule(body: CategoryRuleBody) -> dict[str, Any]:
    """新增或修改分类建议规则（数据库管理，立即影响待标记标的的建议）。"""
    try:
        rule = get_application().etf_categories.save_rule(body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"rule": rule}


@router.post("/categories/rules/{rule_id}/delete")
def delete_etf_category_rule(rule_id: int) -> dict[str, Any]:
    try:
        return get_application().etf_categories.delete_rule(rule_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _is_trading_session() -> bool:
    """交易时段判定; 有交易日历时排除法定节假日, 空库退化为纯时钟判断。"""
    if not realtime.is_trading_time():
        return False
    today = datetime.now().strftime("%Y-%m-%d")
    last = get_calendar_api().last_trading_day(today)
    return last is None or last == today


@router.get("/quotes")
def etf_quotes(codes: str = Query(default="")) -> dict[str, Any]:
    """批量实时行情(腾讯二级市场现价, 不是 IOPV 参考净值)。"""
    wanted = [code.strip() for code in codes.split(",") if code.strip()]
    if not wanted:
        raise HTTPException(status_code=400, detail="codes 不能为空")
    if len(wanted) > MAX_QUOTE_CODES:
        raise HTTPException(status_code=400, detail=f"单次最多查询 {MAX_QUOTE_CODES} 只")
    return {
        "as_of": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "is_trading": _is_trading_session(),
        "quotes": realtime.fetch_quotes(wanted),
    }


@router.get("/{code}/history")
def etf_history(code: str, limit: int = Query(default=800, ge=1, le=6000)) -> dict:
    rows = daily_repo.history(code, limit)
    if not rows:
        raise HTTPException(status_code=404, detail=f"{code} 无K线数据")
    return {"code": code, "rows": rows}


def _live_bar(code: str) -> dict[str, Any] | None:
    """用实时行情合成当日未收盘日K; 取不到行情或现价无效返回 None。"""
    quote = realtime.fetch_quotes([code]).get(code)
    if quote is None:
        return None
    stamp = quote.get("time")
    price = quote.get("price")
    if not isinstance(stamp, str) or len(stamp) < 10 or not isinstance(price, float) or price <= 0:
        return None

    def _num(key: str, fallback: float) -> float:
        value = quote.get(key)
        return value if isinstance(value, float) and value > 0 else fallback

    return {
        "date": stamp[:10],
        "open": _num("open", price),
        "close": price,
        "high": _num("high", price),
        "low": _num("low", price),
        "volume": _num("volume", 0.0),
    }


def _with_live_bar(code: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """追加当日实时K线(库里已有当日K线或行情不可用时原样返回)。"""
    bar = _live_bar(code)
    if bar is None or (rows and str(rows[-1]["date"]) >= bar["date"]):
        return rows
    return [*rows, bar]


@router.get("/{code}/kline")
def etf_kline(
    code: str,
    period: str = Query(default="day"),
    limit: int = Query(default=750, ge=1, le=6000),
    live: bool = Query(default=False),
    end: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),  # noqa: UP045 — py3.9 运行时无法解析 `X | None`
) -> dict:
    """指定周期K线 + MACD; MACD 在全历史上计算后再截取展示窗口, 避免窗口起点失真。

    end 给定时只保留该日及之前的行(含 MACD 预热), 供节点展开查看历史节点附近的走势。
    """
    if period not in aggregate.PERIODS:
        raise HTTPException(status_code=400, detail=f"period 仅支持 {aggregate.PERIODS}")
    rows = _all_bars(code)
    if end and end < rows[-1]["date"]:
        live = False
    if live and period == "day":
        rows = _with_live_bar(code, rows)
    if end:
        rows = [r for r in rows if r["date"] <= end]
    bars = _period_bars(rows, period)
    return {
        "code": code,
        "period": period,
        "bars": bars[-limit:],
        "state": state_mod.latest(bars, period),
    }


@router.get("/{code}/macd-states")
def etf_macd_states(code: str) -> dict:
    """当日/当周/当月的 MACD 收敛扩散与水上水下状态(周线跳过未确认的当周)。"""
    rows = _all_bars(code)
    states = {period: state_mod.latest(_period_bars(rows, period), period) for period in aggregate.PERIODS}
    return {"code": code, "states": states}


@router.get("/{code}/shares")
def etf_shares(code: str, limit: int = Query(default=2000, ge=1, le=5000)) -> dict:
    rows = shares_repo.history(code, limit)
    if not rows:
        raise HTTPException(status_code=404, detail=f"{code} 无份额数据")
    events = {str(e["date"])[:10]: e for e in shares_repo.scale_events(code)}
    for row in rows:
        event = events.get(str(row["date"])[:10])
        row["event"] = event["method"] if event else None
        row["ratio"] = round(float(event["ratio"]), 6) if event else None
    return {"code": code, "rows": rows}
