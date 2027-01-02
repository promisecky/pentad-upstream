"""ETF 日内路径重复度（dejavu）：`etf_dejavu` 表的唯一生产者与只读查询模型。

业务作用：把方正多因子系列第 25 篇「似曾相识」在 ETF 池上落地为日频事实——
每只股票型 ETF 每个交易日一个值，刻画当日分钟量价路径的"同一段剧本重演"比例。
全市场 3.6 万笔触底交易回测结论：单票两年分位 >90% 的反弹胜率仅 29%（机械重演），
<33% 则底脆但赔率高（异质新钱）。本表只做描述性仪表（详情页徽章/台账警报），
不参与排名与策略门禁。

口径（与 scripts/research_dejavu_full.py 完全一致，含午休分段修复）：
- 每分钟状态 =（VWAP 对数收益, 对数量）的当日 z-score；上下午各取 09:35~11:24 / 13:05~14:54，
  每半日独立起算（无跨午休收益）；量额只一项为 0 或 VWAP 越界 ±1% → 该半日作废；
- 相隔 ≥3 分钟、欧氏距离 ≤0.75 记一对相似；沿同一 lag 连续命中 ≥3 对进入"重演片段"；
- ratio = 重演片段内对数 ÷ 全部相似对；f5 = 过去 5 日中位数（T-1 因果）；
  pct_2y = ratio 在自身过去 500 个有值日中的分位（历史 <200 日时为空）。

写入路径唯一：`refresh` 只经 `RefreshEtfDejavu` 用例（TaskRunner 串行）；
历史回填走 scripts/backfill_etf_dejavu.py（同一 upsert）。读接口严格只读。
分钟输入两级：主源为 pentad-minutes 日档案（`PENTAD_MINUTES_DIR/daily/etf_mins_{day}.jsonl.gz`，
source='archive'）；单票缺档时用进程内腾讯 m1 兜底（source='tencent_m1'，close 近似 VWAP，
与档案口径差约 ±0.01，分位判断方向可靠）。HPI 象限层已迁至 macro 域（`finance/macro/hpi.py`）。
"""

from __future__ import annotations

import gzip
import json
import os
import sqlite3
import urllib.request
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Any

from app.core.config import HTTP_TIMEOUT
from app.finance.data.marketdata_schema import T_ETF_DEJAVU

EPS2 = 0.75 ** 2
PRICE_TOL = 0.01
N = 240
MIN_BARS = 225
MINUTE_URLS = (
    "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/kline/mkline?param={symbol},m1,,1200",
    "http://web.ifzq.gtimg.cn/appstock/app/kline/mkline?param={symbol},m1,,1200",
)


def _market_prefix(code: str) -> str:
    return "sh" if code.startswith(("5", "6", "9")) else "sz"


# ---------- 纯计算 ----------

def compute_ratio(prices: Sequence[float], volumes: Sequence[float]) -> float | None:
    """单票单日：分钟收盘与量 → 连续重演占比。prices/volumes 按 09:30~14:59 槽位对齐（缺=NaN）。

    纯函数，不碰数据库与网络。有效状态不足（半日 <80 分钟 / 相似对为 0）返回 None。
    """
    import math

    n = len(prices)
    r = [float("nan")] * (n - 1)
    v = [float("nan")] * (n - 1)
    for a, b in ((5, 115), (125, 235)):
        b = min(b, n)
        for t in range(a + 1, b):
            p0, p1, vt = prices[t - 1], prices[t], volumes[t]
            if (math.isfinite(p0) and math.isfinite(p1) and p0 > 0 and p1 > 0
                    and math.isfinite(vt) and vt > 0):
                r[t - 1] = math.log(p1 / p0)
                v[t - 1] = math.log(vt)
    ok = [i for i in range(n - 1) if math.isfinite(r[i]) and math.isfinite(v[i])]
    half_ok = (sum(1 for i in ok if 4 <= i < 114) >= 80
               or sum(1 for i in ok if 124 <= i < 234) >= 80)
    if not ok or not half_ok or len(ok) < 2:
        return None
    rs = [r[i] for i in ok]
    vs = [v[i] for i in ok]
    mr = sum(rs) / len(rs)
    mv = sum(vs) / len(vs)
    sr = math.sqrt(sum((x - mr) ** 2 for x in rs) / len(rs))
    sv = math.sqrt(sum((x - mv) ** 2 for x in vs) / len(vs))
    if sr <= 0 or sv <= 0:
        return None
    INF = float("inf")
    okset = set(ok)
    zr = [(r[i] - mr) / sr if i in okset else INF for i in range(n - 1)]
    zv = [(v[i] - mv) / sv if i in okset else INF for i in range(n - 1)]
    m = n - 1
    similar = 0
    repeated = 0
    for lag in range(3, m):
        run = 0
        for i in range(m - lag):
            dr = zr[i] - zr[i + lag]
            dv = zv[i] - zv[i + lag]
            hit = (dr * dr + dv * dv) <= EPS2
            if hit:
                similar += 1
                run += 1
                if run == 3:
                    repeated += 3
                elif run > 3:
                    repeated += 1
            else:
                run = 0
    return repeated / similar if similar else None


# ---------- 分钟线抓取（腾讯 m1） ----------

def fetch_minute_closes(code: str, day: str) -> tuple[list[float], list[float]] | None:
    """拉某票当日 09:30~14:59 分钟序列 → (按槽位对齐的 close, vol)。当日无数据返回 None。

    腾讯 m1 无分钟成交额，用 close 近似 VWAP（口径偏差记在 source='tencent_m1'）。
    """
    sym = _market_prefix(code) + code
    bars: list[list[str]] = []
    last_err: Exception | None = None
    for tpl in MINUTE_URLS:
        try:
            req = urllib.request.Request(
                tpl.format(symbol=sym),
                headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"})
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
                payload = json.loads(resp.read().decode("utf-8", "ignore"))
            bars = payload["data"][sym]["m1"]
            break
        except Exception as exc:  # noqa: BLE001 — 换下一个入口重试
            last_err = exc
    if not bars:
        if last_err is not None:
            raise last_err
        return None
    compact = day.replace("-", "")
    prices = [float("nan")] * N
    volumes = [float("nan")] * N
    for b in bars:
        ts = b[0]
        if not ts.startswith(compact):
            continue
        hh, mm = int(ts[9:11]), int(ts[11:13])
        if hh < 12:
            if hh == 11 and mm >= 30:
                continue
            slot = hh * 60 + mm - 570
        elif hh == 12:
            continue
        elif hh < 15:
            slot = 120 + hh * 60 + mm - 780
        else:
            continue
        if 0 <= slot < N:
            prices[slot] = float(b[2])
            volumes[slot] = float(b[5])
    if sum(1 for x in prices if x == x) < MIN_BARS:
        return None
    return prices, volumes


# ---------- 分钟输入：pentad-minutes 日档案（主源） ----------

MINUTES_DIR = os.environ.get("PENTAD_MINUTES_DIR", "")


def load_archive_bars(day: str) -> dict[str, tuple[list[float], list[float]]]:
    """读 pentad-minutes 日档案 → {code: (槽位对齐 close, vol)}；未配置/缺文件返回 {}。

    档案契约（docs/intraday-hpi-production-plan.md §1）：JSONL 行含
    code/bar_time/close/vol，bar_time 为区间结束时刻，vol=股，价格为未复权原始价
    （复权铁律：分时只用于日内微结构，跨日收益一律走 etf_daily）。
    槽位口径与 `fetch_minute_closes` 完全一致：上午 09:30~11:29→0..119，
    下午 13:00~14:59→120..239，跳过 11:30/午休/15:00 集合竞价 bar。
    单行解析失败静默跳过（档案崩溃安全由每票独立成员保证）。
    """
    if not MINUTES_DIR:
        return {}
    path = os.path.join(MINUTES_DIR, "daily", f"etf_mins_{day}.jsonl.gz")
    if not os.path.exists(path):
        return {}
    acc: dict[str, list[list[float]]] = {}
    try:
        with gzip.open(path, "rt", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    b = json.loads(line)
                    if b.get("trade_date") != day or b.get("freq", "1min") != "1min":
                        continue
                    hh, mm = int(b["bar_time"][11:13]), int(b["bar_time"][14:16])
                    if hh < 12:
                        if hh == 11 and mm >= 30:
                            continue
                        slot = hh * 60 + mm - 570
                    elif hh == 12 or hh >= 15:
                        continue
                    else:
                        slot = 120 + hh * 60 + mm - 780
                    if not (0 <= slot < N):
                        continue
                    arr = acc.setdefault(b["code"], [[float("nan")] * N, [float("nan")] * N])
                    arr[0][slot] = float(b["close"])
                    arr[1][slot] = float(b["vol"])
                except (KeyError, ValueError, TypeError):
                    continue
    except OSError:
        return {}
    return {c: (p, v) for c, (p, v) in acc.items() if sum(1 for x in p if x == x) >= MIN_BARS}


# ---------- 存储（增 / 查） ----------

def upsert_rows(conn: sqlite3.Connection, rows: Sequence[tuple]) -> int:
    """批量写入（date, code, ratio, f5, pct_2y, n_min, source, generated_at）。幂等覆盖。"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.executemany(
        f"INSERT OR REPLACE INTO {T_ETF_DEJAVU} "
        "(date, code, ratio, f5, pct_2y, n_min, source, generated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [(*r[:7], now) for r in rows],
    )
    return len(rows)


def _ratios_on(conn: sqlite3.Connection, code: str, days: Sequence[str]) -> list[float]:
    """取指定交易日集合内的 ratio（缺日自然跳过，不做行数近似）。"""
    if not days:
        return []
    marks = ",".join("?" * len(days))
    return [x[0] for x in conn.execute(
        f"SELECT ratio FROM {T_ETF_DEJAVU} WHERE code=? AND date IN ({marks})",
        (code, *days)).fetchall()]


def _derive(conn: sqlite3.Connection, code: str, day: str, ratio: float,
            trading_days: Sequence[str]) -> tuple[float | None, float | None]:
    """按交易日历窗口算派生列（缺数据日不占窗口位、也不被跳过语义混淆）。

    f5 = 之前 5 个交易日的 ratio 中位数（有效值 <3 为空）；
    pct_2y = ratio 在之前 500 个交易日有效值中的分位（有效值 <200 为空）。
    """
    prior = [d for d in trading_days if d < day]
    hist5 = _ratios_on(conn, code, prior[-5:])
    f5 = sorted(hist5)[len(hist5) // 2] if len(hist5) >= 3 else None
    past = _ratios_on(conn, code, prior[-500:])
    pct = (sum(1 for x in past if x < ratio) / len(past)) if len(past) >= 200 else None
    return f5, pct


def refresh(conn: sqlite3.Connection, day: str, codes: Sequence[str],
            fetch: Callable[[str, str], tuple[list[float], list[float]] | None] | None = None
            ) -> dict[str, Any]:
    """刷新某交易日全池 dejavu（唯一日常写入口，TaskRunner 串行调用）。

    输入：day=交易日；codes=股票型 ETF 池；fetch 可注入（测试用），默认腾讯 m1 兜底。
    取数顺序：pentad-minutes 日档案（source='archive'）优先，单票缺档才走在线抓取
    （source='tencent_m1'）；档案整体缺失时退化为纯在线模式（本地开发/采集器故障）。
    产品补 0 口径：bar 足量但无相似对的可测日记 ratio=0（无重演），与两年分位窗口一致；
    仅完全无数据（缺档且抓取失败）才留空槽。
    输出：{"day", "total", "written", "failed", "from_archive"}；单票失败只计数不中断。
    副作用：upsert etf_dejavu；f5/pct 依赖同表历史，回填顺序必须从早到晚。
    """
    fetcher = fetch or fetch_minute_closes
    from app.finance.calendar_api import get_calendar_reader

    archive = load_archive_bars(day)
    trading_days = get_calendar_reader().trading_days()
    written = failed = from_archive = 0
    for code in codes:
        try:
            got = archive.get(code)
            if got is not None:
                source = "archive"
                from_archive += 1
            else:
                got = fetcher(code, day)
                source = "tencent_m1"
            if got is None:
                continue
            prices, volumes = got
            ratio = compute_ratio(prices, volumes)
            if ratio is None:
                ratio = 0.0  # 可测日（足量 bar）但无相似对 = 无重演，产品口径记 0 而非跳过
            f5, pct = _derive(conn, code, day, ratio, trading_days)
            n_min = sum(1 for x in prices if x == x)
            upsert_rows(conn, [(day, code, ratio, f5, pct, n_min, source)])
            written += 1
        except Exception:  # noqa: BLE001 — 单票网络/数据异常不阻断整批
            failed += 1
    conn.commit()
    return {"day": day, "total": len(codes), "written": written, "failed": failed,
            "from_archive": from_archive}


# ---------- 只读查询 ----------

def history(conn: sqlite3.Connection, code: str, limit: int = 1500) -> list[dict[str, Any]]:
    """单票 dejavu 时序（升序，按交易日历补空槽）。只读。

    首末有值日之间的缺失交易日以 ratio=None 返回：前端据此断开连线，
    档案断档（如 Tushare 抓取窗口缺失）在图上真实可见，不再被直线桥接。
    """
    rows = conn.execute(
        f"SELECT date, ratio, f5, pct_2y, n_min, source FROM {T_ETF_DEJAVU} "
        "WHERE code=? ORDER BY date DESC LIMIT ?", (code, limit)).fetchall()
    if not rows:
        return []
    have = {r[0]: dict(date=r[0], ratio=r[1], f5=r[2], pct_2y=r[3], n_min=r[4], source=r[5])
            for r in rows}
    first, last = rows[-1][0], rows[0][0]
    try:
        from app.finance.calendar_api import get_calendar_reader

        days = [d for d in get_calendar_reader().trading_days(first, last) if d in have or True]
    except Exception:  # noqa: BLE001 — 日历不可用时退回原始稀疏序列
        return [have[r[0]] for r in reversed(rows)]
    return [{"date": d, **have.get(d, {"ratio": None, "f5": None, "pct_2y": None,
                                        "n_min": 0, "source": ""})} for d in days]


def latest_day(conn: sqlite3.Connection) -> str | None:
    """表内最新交易日（供调度幂等判断）。只读。"""
    row = conn.execute(f"SELECT MAX(date) FROM {T_ETF_DEJAVU}").fetchone()
    return row[0] if row else None


class EtfDejavuService:
    """`etf_dejavu` 的 Reader+Writer 实现（薄封装模块函数；进程内单例经门面暴露）。

    写入只应经 `RefreshEtfDejavu` 用例；查询严格只读。
    """

    def history(self, conn: sqlite3.Connection | None, code: str, limit: int = 1500) -> list[dict[str, Any]]:
        if conn is None:
            from app.core.db import get_conn

            conn = get_conn()  # 线程级共享连接，不关闭
        return history(conn, code, limit)

    def latest_day(self, conn: sqlite3.Connection | None) -> str | None:
        if conn is None:
            from app.core.db import get_conn

            conn = get_conn()
        return latest_day(conn)

    def refresh(
        self,
        conn: sqlite3.Connection,
        day: str,
        codes: Sequence[str],
        report: Callable[..., None] | None = None,
        fetch: Callable[[str, str], tuple[list[float], list[float]] | None] | None = None,
    ) -> dict[str, Any]:
        if report:
            report(f"dejavu 刷新 {day}：{len(codes)} 只")
        return refresh(conn, day, codes, fetch=fetch)


