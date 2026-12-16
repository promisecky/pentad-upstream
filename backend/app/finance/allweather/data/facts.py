"""全天候引擎的事实读取：只读 L1/L2/L4 事实，装配成纯引擎的 DayFacts。"""

from __future__ import annotations

import json
import sqlite3
import zlib
from typing import Any

from app.core.contracts import UP_RATIO_MA_MIN_PERIODS, UP_RATIO_MA_WINDOW
from app.finance.allweather.data.store import latest_fact_date
from app.finance.allweather.data.theme_flow import build_theme_risk_multipliers
from app.finance.allweather.engine.models import (
    AttackDay,
    AttackRank,
    DayFacts,
    DefenseCandidate,
    DefenseDay,
    EngineState,
    MacroDay,
    Quote,
)
from app.finance.allweather.engine.overlay import (
    build_exposure_series,
    compute_vol20_series,
    vol20_asof,
)
from app.finance.marketdata.repositories import adjustments as adjust_repo
from app.finance.rankings.constants import ATTACK_RULE_VERSION, DEFENSE_RULE_VERSION, TREASURY_CODE


class AllWeatherDataError(RuntimeError):
    """事实层不自洽（版本/日期/行数）时直接失败，不用错误数据继续回测。"""


def _bool(value: Any) -> bool | None:
    if value is None:
        return None
    return bool(value)


class FactsRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.calendar = tuple(
            str(row[0])[:10]
            for row in conn.execute("SELECT date FROM trade_calendar ORDER BY date")
        )
        self.names = {
            str(row[0]): row[1]
            for row in conn.execute("SELECT code, name FROM etfs")
        }
        self.qfq_revision = adjust_repo.qfq_revision(conn) or ""
        self.macro_rows = {
            str(row["signal_date"])[:10]: dict(row)
            for row in conn.execute("SELECT * FROM fact_macro_daily ORDER BY signal_date")
        }
        self._macro_dates = sorted(self.macro_rows)
        self.up_ratio_ma10_by_date = self._build_up_ratio_ma10()
        self._hs300_closes = self._load_hs300_closes()
        self._overlay_vol_dates, self._overlay_vols = compute_vol20_series(
            self._hs300_closes
        )
        overlay_dates = sorted(
            set(self.calendar) | set(self._hs300_closes) | set(self.macro_rows)
        )
        self.overlay_exposure_by_date = build_exposure_series(
            overlay_dates, self._overlay_vol_dates, self._overlay_vols
        )
        self.theme_risk_multiplier_by_date = build_theme_risk_multipliers(
            self.conn, self.calendar
        )

    @staticmethod
    def _average_up_ratio(window: list[Any]) -> float | None:
        values = [float(value) for value in window if value is not None]
        if len(values) < UP_RATIO_MA_MIN_PERIODS:
            return None
        return round(sum(values) / len(values), 6)

    def _build_up_ratio_ma10(self) -> dict[str, float | None]:
        """按交易日滚动 10 期 ret1_up_ratio，保留与原回测一致的 min_periods=5。"""
        result: dict[str, float | None] = {}
        window: list[Any] = []
        for day in self._macro_dates:
            window.append(self.macro_rows[day].get("ret1_up_ratio"))
            if len(window) > UP_RATIO_MA_WINDOW:
                window.pop(0)
            result[day] = self._average_up_ratio(window)
        return result

    def up_ratio_ma10(self, day: str) -> float | None:
        return self.up_ratio_ma10_by_date.get(day)

    def projected_up_ratio_ma10(self, day: str, current_ratio: float | None) -> float | None:
        """用 day 之前最后 9 条日度事实 + day 的盘中上涨占比估算当日 10 日均值。"""
        if current_ratio is None:
            return None
        prior = [item for item in self._macro_dates if item < day][-(UP_RATIO_MA_WINDOW - 1) :]
        window = [self.macro_rows[item].get("ret1_up_ratio") for item in prior]
        window.append(float(current_ratio))
        return self._average_up_ratio(window)


    def _load_hs300_closes(self) -> dict[str, float]:
        """读取沪深300收盘价；index_daily 为主，fact_macro_daily 补缺口。"""
        closes: dict[str, float] = {}
        try:
            for row in self.conn.execute(
                "SELECT signal_date, hs300_close FROM fact_macro_daily "
                "WHERE hs300_close IS NOT NULL AND hs300_close > 0 ORDER BY signal_date"
            ):
                day = str(row[0])[:10]
                closes[day] = float(row[1])
        except sqlite3.Error:
            pass
        try:
            for row in self.conn.execute(
                "SELECT date, close FROM index_daily "
                "WHERE (code='000300' OR CAST(code AS TEXT)='300') "
                "AND close IS NOT NULL AND close > 0 ORDER BY date"
            ):
                day = str(row[0])[:10]
                closes[day] = float(row[1])
        except sqlite3.Error:
            pass
        return closes

    def overlay_vol20(self, day: str) -> float | None:
        """截至 day 收盘后最近一个可计算的沪深300 20 日年化波动率。"""
        return vol20_asof(str(day)[:10], self._overlay_vol_dates, self._overlay_vols)

    def overlay_exposure_for_day(self, day: str) -> float:
        """按连续历史预热得到的 day 日开盘适用暴露，用于冷启动初始状态。"""
        return self.overlay_exposure_by_date.get(str(day)[:10], 1.0)

    def theme_risk_multiplier(self, day: str) -> float:
        """行业/主题 ETF 份额过热乘数（0.5~1），历史不足默认 1.0。"""
        return self.theme_risk_multiplier_by_date.get(str(day)[:10], 1.0)

    # ------------------------------------------------------------------ range
    def trading_days(self, start: str, end: str) -> list[str]:
        return [day for day in self.calendar if start <= day <= end]

    def first_trading_day(self, start: str) -> str | None:
        for day in self.calendar:
            if day >= start:
                return day
        return None

    def latest_complete_date(self) -> str | None:
        return latest_fact_date(self.conn)

    # ------------------------------------------------------------------ macro
    def _macro(self, day: str) -> MacroDay | None:
        row = self.macro_rows.get(day)
        carried = False
        if row is None:
            previous = [date for date in self.macro_rows if date < day]
            if not previous:
                return None
            row = self.macro_rows[max(previous)]
            carried = True
        return MacroDay(
            date=str(row["signal_date"])[:10],
            risk_condition=bool(row["risk_condition"]),
            breadth60=row.get("breadth60"),
            breadth_threshold=row.get("breadth_threshold"),
            up_ratio_ma10=self.up_ratio_ma10_by_date.get(str(row["signal_date"])[:10]),
            hs300_close=row.get("hs300_close"),
            hs300_ma250=row.get("hs300_ma250"),
            hs300_below_ma250=_bool(row.get("hs300_below_ma250")),
            carried=carried,
        )

    # ------------------------------------------------------------------ ranks
    def _run(self, strategy: str, day: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM ranking_run WHERE strategy=? AND signal_date=?",
            (strategy, day),
        ).fetchone()

    def _run_usable(self, strategy: str, day: str, run: sqlite3.Row | None) -> str | None:
        """返回不可用原因；None 表示日期/版本/行数校验通过。"""
        if run is None:
            return "missing"
        status = str(run["status"])
        if status == "failed":
            return "failed"
        if status not in {"ok", "empty"}:
            return "failed"
        if str(run["data_through"] or "")[:10] != day:
            return "missing"
        if self.qfq_revision and str(run["qfq_revision"] or "") != self.qfq_revision:
            return "failed"
        expected = ATTACK_RULE_VERSION if strategy == "attack" else DEFENSE_RULE_VERSION
        if run["rule_version"] != expected:
            return "failed"
        return None

    def _attack(self, day: str) -> AttackDay:
        run = self._run("attack", day)
        reason = self._run_usable("attack", day, run)
        if reason is not None:
            return AttackDay(day, reason, (), str(run["data_through"])[:10] if run else None)
        status = str(run["status"])
        if status == "empty":
            return AttackDay(day, "empty", (), day)
        rows = self.conn.execute(
            "SELECT code, score, rank FROM ranking_daily "
            "WHERE strategy='attack' AND signal_date=? AND in_pool=1 ORDER BY rank",
            (day,),
        ).fetchall()
        if int(run["rows_total"] or 0) != len(rows):
            return AttackDay(day, "failed", (), day)
        if int(run["universe"] or 0) <= 0:
            return AttackDay(day, "failed", (), day)
        shares_through = str(run["shares_through"] or "")[:10]
        if not shares_through or shares_through >= day:
            return AttackDay(day, "failed", (), day)
        return AttackDay(
            day,
            "ok",
            tuple(AttackRank(str(row["code"]), int(row["rank"]), row["score"]) for row in rows),
            day,
        )

    def _defense(self, day: str) -> DefenseDay:
        run = self._run("defense", day)
        reason = self._run_usable("defense", day, run)
        if reason is not None:
            return DefenseDay(day, reason, (), str(run["data_through"])[:10] if run else None)
        status = str(run["status"])
        rows = self.conn.execute(
            "SELECT code, score, rank, status FROM ranking_daily "
            "WHERE strategy='defense' AND signal_date=? ORDER BY rank",
            (day,),
        ).fetchall()
        if int(run["rows_total"] or 0) != len(rows):
            return DefenseDay(day, "failed", (), day)
        if status == "empty" and rows:
            return DefenseDay(day, "failed", (), day)
        selected = [row for row in rows if str(row["status"]) == "selected"]
        if not selected:
            return DefenseDay(day, "empty", (), day)
        detail_row = self.conn.execute(
            "SELECT payload FROM ranking_detail_daily WHERE strategy='defense' AND signal_date=?",
            (day,),
        ).fetchone()
        if detail_row is None:
            return DefenseDay(day, "failed", (), day)
        try:
            detail = json.loads(zlib.decompress(detail_row["payload"]))["details"]
        except (KeyError, ValueError, zlib.error, TypeError):
            return DefenseDay(day, "failed", (), day)
        candidates: list[DefenseCandidate] = []
        for row in selected:
            code = str(row["code"])
            item = detail.get(code)
            if not isinstance(item, dict) or not item.get("selected"):
                return DefenseDay(day, "failed", (), day)
            vol = item.get("vol")
            if not isinstance(vol, (int, float)) or vol <= 0:
                return DefenseDay(day, "failed", (), day)
            candidates.append(
                DefenseCandidate(
                    code=code,
                    rank=int(row["rank"]) if row["rank"] is not None else None,
                    name=item.get("name") or self.names.get(code),
                    score=row["score"],
                    selected=True,
                    vol=float(vol),
                    theme=item.get("theme"),
                )
            )
        return DefenseDay(day, "ok", tuple(candidates), day)

    # ----------------------------------------------------------------- quotes
    def _quotes(self, day: str, codes: set[str]) -> dict[str, Quote]:
        result: dict[str, Quote] = {}
        if not codes:
            return result
        ordered = sorted(codes)
        placeholders = ",".join("?" for _ in ordered)
        rows = self.conn.execute(
            f"SELECT code, date, close FROM etf_daily WHERE date=? AND code IN ({placeholders})",
            (day, *ordered),
        ).fetchall()
        exact = {
            str(row["code"]): (str(row["date"])[:10], row["close"])
            for row in rows
            if row["close"] is not None
        }
        for code in ordered:
            hit = exact.get(code)
            if hit is not None:
                result[code] = Quote(code=code, close=hit[1], price_date=hit[0], stale=False)
                continue
            row = self.conn.execute(
                "SELECT date, close FROM etf_daily WHERE code=? AND date<=? AND close IS NOT NULL "
                "ORDER BY date DESC LIMIT 1",
                (code, day),
            ).fetchone()
            if row is None:
                result[code] = Quote(code=code, close=None, price_date=None, stale=True)
            else:
                result[code] = Quote(
                    code=code,
                    close=row["close"],
                    price_date=str(row["date"])[:10],
                    stale=True,
                )
        return result

    def quotes_for(self, day: str, codes: set[str]) -> dict[str, Quote]:
        """给定代码的当日/最近收盘；供正式日度与今日预估共用。"""
        return self._quotes(day, codes)

    # -------------------------------------------------------------------- day
    def settled(self, day: str) -> tuple[bool, str]:
        """正式日度的最小数据边界：宏微观/指数/两条排名都必须是当日 settled。"""
        macro = self.macro_rows.get(day)
        if macro is None or macro.get("hs300_close") is None:
            return False, "macro_not_settled"
        attack = self._attack(day)
        if attack.status not in {"ok", "empty"}:
            return False, f"attack_{attack.status}"
        defense = self._defense(day)
        if defense.status not in {"ok", "empty"}:
            return False, f"defense_{defense.status}"
        index = self.conn.execute(
            "SELECT 1 FROM index_daily WHERE code='000300' AND date=?", (day,)
        ).fetchone()
        if index is None:
            return False, "index_not_settled"
        return True, "ok"

    def load_day(self, day: str, state: EngineState) -> DayFacts:
        attack = self._attack(day)
        defense = self._defense(day)
        codes = {holding.code for holding in state.holdings}
        codes.update(row.code for row in attack.ranks)
        codes.update(row.code for row in defense.candidates)
        codes.add(TREASURY_CODE)
        return DayFacts(
            date=day,
            calendar=self.calendar,
            macro=self._macro(day),
            attack=attack,
            defense=defense,
            quotes=self._quotes(day, codes),
            names=self.names,
            qfq_revision=self.qfq_revision,
            overlay_vol20=self.overlay_vol20(day),
            theme_risk_multiplier=self.theme_risk_multiplier(day),
        )
