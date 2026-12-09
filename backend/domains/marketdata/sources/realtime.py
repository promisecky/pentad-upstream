"""腾讯实时行情(二级市场现价), 供周度当周盯盘使用。

`qt.gtimg.cn/q=` 支持一次批量查询数十只标的, 返回 GBK 文本、字段以 `~` 分隔。
这里只有二级市场成交价, **没有 IOPV/参考净值**, 前端必须标注为"现价"而不是净值。
15 秒轮询用短 TTL 缓存合并并发请求; 上游异常时沿用旧缓存或返回空, 不抛错。
"""

from __future__ import annotations

import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Union

from domains.shared.config import HTTP_TIMEOUT, QUOTE_BATCH_SIZE, QUOTE_BATCH_WORKERS, QUOTE_CACHE_TTL_SEC

QUOTE_URL = "https://qt.gtimg.cn/q={symbols}"
TRADING_SESSIONS = (((9, 15), (11, 30)), ((13, 0), (15, 0)))  # 连续竞价(含开盘集合竞价段)

# 腾讯返回字段下标(按 `~` 切分后), 其余字段(买卖五档等)本系统不用。
_IDX_NAME = 1
_IDX_CODE = 2
_IDX_PRICE = 3
_IDX_PREV_CLOSE = 4
_IDX_OPEN = 5
_IDX_VOLUME = 6
_IDX_TIME = 30
_IDX_CHANGE = 31
_IDX_PCT = 32
_IDX_HIGH = 33
_IDX_LOW = 34
_IDX_AMOUNT_WAN = 37

Quote = dict[str, Union[float, str, None]]

_CACHE: dict[str, tuple[float, Quote]] = {}
_lock = threading.Lock()


def _market_prefix(code: str) -> str:
    if code == "000300":  # 沪深300指数: 与 ETF 共用同一套现价解析
        return "sh"
    if code.startswith(("51", "52", "56", "58")):
        return "sh"
    if code.startswith(("15", "16")):
        return "sz"
    raise ValueError(f"无法识别的场内基金代码段: {code}")


def _f(raw: str) -> float | None:
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def _fmt_time(raw: str) -> str | None:
    if len(raw) < 14 or not raw.isdigit():
        return None
    return f"{raw[0:4]}-{raw[4:6]}-{raw[6:8]} {raw[8:10]}:{raw[10:12]}:{raw[12:14]}"


def is_trading_time(now: datetime | None = None) -> bool:
    """周一至周五的连续竞价时段; 只判断时钟, 法定节假日由调用方叠加交易日历排除。"""
    cur = now or datetime.now()
    if cur.weekday() >= 5:
        return False
    minutes = cur.hour * 60 + cur.minute
    return any(
        start_h * 60 + start_m <= minutes < end_h * 60 + end_m
        for (start_h, start_m), (end_h, end_m) in TRADING_SESSIONS
    )


def _parse_line(line: str) -> tuple[str, Quote] | None:
    """解析 `v_sh510300="..."` 单行; 停牌/无效标的(现价<=0)直接丢弃。"""
    if "=" not in line:
        return None
    payload = line.split("=", 1)[1].strip().rstrip(";").strip('"')
    fields = payload.split("~")
    if len(fields) <= _IDX_AMOUNT_WAN:
        return None
    price = _f(fields[_IDX_PRICE])
    if price is None or price <= 0:
        return None
    pct = _f(fields[_IDX_PCT])
    return fields[_IDX_CODE], {
        "name": fields[_IDX_NAME] or None,
        "price": price,
        "prev_close": _f(fields[_IDX_PREV_CLOSE]),
        "open": _f(fields[_IDX_OPEN]),
        "high": _f(fields[_IDX_HIGH]),
        "low": _f(fields[_IDX_LOW]),
        "change": _f(fields[_IDX_CHANGE]),
        "pct": None if pct is None else round(pct / 100, 6),  # 统一成小数, 与其它收益字段口径一致
        "volume": _f(fields[_IDX_VOLUME]),
        "amount_wan": _f(fields[_IDX_AMOUNT_WAN]),
        "time": _fmt_time(fields[_IDX_TIME]),
    }


def _fetch_batch(codes: list[str], timeout: float | None = None) -> dict[str, Quote]:
    symbols = []
    for code in codes:
        try:
            symbols.append(f"{_market_prefix(code)}{code}")
        except ValueError:
            continue
    if not symbols:
        return {}
    url = QUOTE_URL.format(symbols=urllib.parse.quote(",".join(symbols), safe=","))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"})
    with urllib.request.urlopen(req, timeout=timeout or HTTP_TIMEOUT) as resp:
        text = resp.read().decode("gbk", errors="replace")
    quotes: dict[str, Quote] = {}
    for line in text.split(";"):
        parsed = _parse_line(line.strip())
        if parsed is not None:
            quotes[parsed[0]] = parsed[1]
    return quotes


def clear_cache() -> None:
    """手动全量拉取前清空行情缓存, 保证下一次 fetch 真正冷拉上游并测出真实耗时。"""
    with _lock:
        _CACHE.clear()


def fetch_quotes(codes: list[str], timeout: float | None = None) -> dict[str, Quote]:
    """批量取实时行情; 非法代码跳过, 上游失败回退旧缓存, 全部失败返回空字典。

    timeout 供首屏接口限制等待时间, 默认沿用全局 HTTP_TIMEOUT。
    """
    wanted = list(dict.fromkeys(code for code in codes if code))
    now = time.time()
    result: dict[str, Quote] = {}
    missing: list[str] = []
    with _lock:
        for code in wanted:
            hit = _CACHE.get(code)
            if hit is not None and now - hit[0] < QUOTE_CACHE_TTL_SEC:
                result[code] = hit[1]
            else:
                missing.append(code)
    batches = [missing[i : i + QUOTE_BATCH_SIZE] for i in range(0, len(missing), QUOTE_BATCH_SIZE)]

    def one(batch: list[str]) -> tuple[list[str], dict[str, Quote]]:
        try:
            if timeout is None:
                return batch, _fetch_batch(batch)
            return batch, _fetch_batch(batch, timeout)
        except Exception as e:  # 上游抖动: 保留旧缓存, 下一次轮询自愈
            print(f"[FETCH] realtime quotes failed: {e}")
            return batch, {}

    with ThreadPoolExecutor(max_workers=QUOTE_BATCH_WORKERS) as pool:
        fetched = list(pool.map(one, batches))
    stamp = time.time()
    with _lock:
        for batch, fresh in fetched:
            for code, quote in fresh.items():
                _CACHE[code] = (stamp, quote)
            for code in batch:
                if code in fresh:
                    continue
                stale = _CACHE.get(code)
                if stale is not None:
                    result[code] = stale[1]
        for _, fresh in fetched:
            result.update(fresh)
    return result
