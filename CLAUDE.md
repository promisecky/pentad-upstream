# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Pentad (repo `dailyscope`): an ETF daily-review and backtest system. FastAPI + SQLite backend, React 18 + antd 5 + ECharts frontend. It answers: today's macro state, what each of three strategies (`core` / `gated` / `defense`) should hold, and how those holdings performed by segment.

`AGENTS.md` is the repo-level rulebook; `docs/rules/{finance,engineering,product,coding}.md` are the detailed rules. Read those before changing behavior. The non-negotiables: no future data in any `signal_date` computation, one canonical entity per concept, strategies are computed only in the backend, and a display-only fix that leaves backend semantics wrong is not a fix.

## Commands

Backend commands run from `backend/` with the repo-root virtualenv (Python 3.9).

```bash
# one-time install
cd backend && python3 -m venv ../.venv && ../.venv/bin/pip install -r requirements.txt
cd ../frontend && npm install

# run (backend has no --reload; restart uvicorn after Python edits)
cd backend && ../.venv/bin/python -m uvicorn main:app --port 8003
cd frontend && npm run dev        # :5177, proxies /api -> 127.0.0.1:8003

# checks required by AGENTS.md — these are green today
cd backend
../.venv/bin/ruff check .
../.venv/bin/python -m pytest -q

cd ../frontend
npm run lint
npm run build                     # includes `tsc`

# single test
cd backend
../.venv/bin/python -m pytest tests/test_execution_engine.py -q
../.venv/bin/python -m pytest tests/test_strategy_state_machine.py::test_defense_triggers_midweek_and_locks_until_node -q

# data backfill CLIs
../.venv/bin/python scripts/analytics_backfill.py --start 2015-01-01
../.venv/bin/python scripts/strategy_backfill.py
../.venv/bin/python scripts/build_seed.py               # regenerate backend/seed snapshots
```

Tests need no network: `tests/conftest.py` redirects `DAILYSCOPE_HOME` to a temp directory and wipes all tables before each test.

From a browser, `/jobs` →「一键准备」 calls `POST /api/data/bootstrap` and polls `GET /api/data/bootstrap`; it is the supported way to populate an empty database.

## Architecture

```text
domains/marketdata/sources/      L1 raw fetch: etfs, etf_daily, etf_shares, etf_share_scale,
                                 trade_calendar, indices, index_daily
        ↓
domains/marketdata/repositories/ SQL read/write for L1 tables
        ↓
domains/scoring/                 features, core six-factor score, rebalance grid, MACD states
        ↓
L2 daily tables                  fact_macro_daily, factor_core_daily, factor_defense_daily
                                 (domains/facts/store.py; built by pipelines/)
        ↓
domains/strategy/                pure state machine + execution engine + daily ledger (no I/O)
        ↓
L3 strategy tables               strategy_ranking / state / holding / trade / event / nav
                                 (pipelines/build/strategy_sync.py + domains/strategy/store.py)
        ↓
L3 daily ledger                  strategy_state_daily / position_daily / trade_ledger
                                 (pipelines/build/ledger.py + nav.py)
        ↓
pages/<页面>/router.py           API adapters; read entities, never recompute strategies
        ↓
frontend/                        React Query hooks -> api/client.ts -> components (read-only)
```

- `backend/main.py` — FastAPI entry, schema bootstrap, starts the refresh scheduler.
- `backend/domains/strategy/state_machine.py` — pure three-strategy transition function.
- `backend/domains/strategy/execution.py` — daily engine that produces segments/nav and truncates a segment on a midweek risk event. Midweek defense uses `defense_by_day`; it must never borrow the next node's basket.
- `backend/domains/contracts.py` — shared strategy parameters: breadth threshold 0.30, corr cap 0.80, equity weight 0.40, treasury `511010`, evaluation start `2018-01-01`.
- `backend/domains/scoring/core/score.py` — core anchor `2015-01-05`, rebalance every 5 trading days, top 5, buffer rank 15, six factors; candidates must also clear AUM/A-share and the same-day AUM-pool median amount (relative liquidity). Defense keeps the absolute `0.5` 亿 floor.
- `backend/domains/strategy/defense.py` — date-parameterized defense basket (`build_at(as_of)`): hard floors, MA60 water-line filter at selection, correlation dedupe, 40/60 inverse-vol weights. v6 liquidity: per-ETF 20-day median amount, cross-sectional median across the defense-eligible pool, with a `0.005` 亿 capital-capacity floor (25万 sleeve, 3-day exit, 2x safety); `liquidity_cutoff_yi` is returned for display. Market breadth/risk comes from `fact_macro_daily`; local constants must stay in sync with `domains/contracts.py`. The preview and the live defense strategy share this selector. `build_cached` keys its in-memory cache by the latest `etf_daily` date **plus that date's row count** and latest shares/macro dates; a partial intraday fill (10 bars) must not survive the close chain (1700 bars). The scheduler clears this cache before warming after every chain.
- `backend/pipelines/build/defense_live.py` — canonical live defense state machine: daily `fact_macro_daily.risk_condition` at close, effective next trading day, midweek trigger locked to the next node, node re-selection/recovery, point-in-time basket from `defense.build_at(as_of)`. Writes defense state/holding/trade/event/ranking/factors and a ledger-derived defense NAV.
- `backend/pipelines/build/strategy_sync.py` — builds the L3 node read model from the fresh legacy `fitted_core_*` / attribution data; creates gated现金 nodes, real entry dates, node trades/events and normalized nav. Core/gated remain legacy; defense is written only by `defense_live.rebuild` (normal nodes re-pointed to core; defense-active nodes keep the live point-in-time basket). The live chain must not call the legacy seed adapters (`backfill_nodes` / `backfill_defense_factors` / `backfill_events`); those remain only for the historical migration CLI.
- `backend/domains/strategy/ledger.py` — pure projection from node decisions to daily positions and atomic trades: both sells and buys execute at decision-day close; daily snapshot after that close.
- `backend/pipelines/build/ledger.py` — rebuilds `strategy_state_daily` / `strategy_position_daily` / `strategy_trade_ledger`; derives decision segments and week/month summaries from the daily rows. Called at the end of `strategy_sync.sync_all`.
- `backend/pipelines/` — `startup/bootstrap.py` (10-stage cold start), `fetch/jobs.py` (individual backfills), `refresh/chain.py` (idempotent chain steps; ends with macro + strategy sync + ledger), `refresh/scheduler.py` (slots and retries).
- `backend/pages/strategy/` — canonical `/api/strategies/*` API: `today/router.py` (`/overview`), `backtest/router.py` (`/compare`), `trades/router.py` (`/ledger`, `/{id}/ledger`, `/{id}/nodes`).

`fitted_core_*` / `fitted_daily_*` are the fresh legacy computation layer; `strategy_*` is the read model consumed by the strategy pages. `/api/dailypick/*` remains for legacy pages and the expanded core-node detail. Do not add new strategy logic to `fitted_*` or the frontend.

## Time semantics (the most common source of bugs)

- `signal_date`: close of the signal day. Any computation for it may read only `date <= signal_date`.
- `trade_date`: actual execution; default is the next trading day after close confirmation.
- `effective_date`: first trading day the new target/holding is actually in force.
- `segment_start` / `segment_end`: the real holding window. **A node is a decision checkpoint, not a promise to hold until the next node.** A midweek risk trigger ends the current segment on the trigger day and starts a new one; never attribute the old segment's return past that date.
- Daily ledger: `strategy_position_daily[date]` is the post-close balance after open buys and close sells; `strategy_trade_ledger` holds only atomic buy/sell rows. A node on the latest loaded bar is executed at that close even when the next calendar day has no bar yet: decisions are built from the full trading calendar and then filtered by `decision_date <= as_of`. Week/month records are aggregations of these daily rows; the period return is compounded from the **daily ledger positions** (same source as the holding contributions), not from `strategy_nav`. There is no separate weekly trade fact.
- Current execution convention in the daily ledger and `strategy_trade`: both sells and buys execute at decision-day close (no intraday buy-order/sell-order round trip). All three `strategy_nav` series are now rebuilt from the daily ledger positions (`pipelines/build/nav.py`), so Backtest/Compare and Trades use the same positions; the legacy attribution NAV is only a historical audit reference. The Trades week/month view uses the ledger-derived return for all strategies. The UI labels this explicitly.
- Segment returns use the ledger execution convention: decision-day close; new buys and existing names are valued from the decision close. Daily ledger/Trades show the actual close-rebalance execution separately.
- Shares are published T+1. The canonical core score/target uses only T-1 shares (strictly before `signal_date`); the node is final at decision close and is not rebuilt when T shares land. The ledger executes both sells and buys at decision-day close. `pre_rank` is intentionally equal to `core_rank`.
- `etf_daily.close` 是前复权 OHLC；AUM/成交额/`amount_z_60` 必须优先用 `raw_close`（未复权收盘），收益/MA/动量才用 qfq。`raw_close` 回填前允许 NULL，回退 qfq。
- `core`: every 5 trading days, top 5 with a top-15 buffer. Candidates must clear AUM ≥2亿 and A-share, then the latest amount must be at least the **same-day AUM-candidate-pool median** (lower median for even counts; `select_core_candidates`). This relative floor replaces v4's absolute 0.5亿 for core. A held name that falls out of the pool is sold, but its sell detail still has to be written — the full scored detail used for sells is computed with `relative_liquidity=False, min_amount_yi=None`. `rebalance` treats a missing ranked code as outside the buffer regardless of pool length (important when the median pool is smaller than buffer 15). **core and defense are independent (v7 semantics, rule v8; `core8-t1-v8` is the persisted id, display name is 进攻策略)**: defense active/trigger never changes core candidates, target, or writes core overrides; core runs its own 5-day cycle. Defense's normal state still follows core by definition. Defense's v6 ranking (20-day median amount + cross-sectional median + 0.005亿 capacity floor) is used only for defense selection/display. The Today core ranking shows all core candidates; defense names are not hidden.
- `gated`: core while HS300 is above MA250, otherwise cash (return 0). Cash nodes must exist in `strategy_state` and the nodes API even though they have no `strategy_holding` rows.
- `defense`: normally core. Risk day = `breadth60 < 30%` **and** HS300 below MA250 → trigger at close, execute next trading day. Holding: 40% inverse-vol equity (top 3 after correlation cap 0.80; a candidate whose decision-day close is below its own MA60 is skipped at selection) + 60% treasury `511010`. Locked until the next node; recovery can only happen at a node. The trigger-day basket must be computed only from data ≤ trigger date. Defense triggers are generated live from `fact_macro_daily.risk_condition`, not from migration nodes.
- Breadth and defense are point-in-time universes: an ETF must have a real bar on `signal_date`/`as_of` to enter the `breadth60` denominator or the defense candidate pool. `ffill` may smooth indicator continuity, but must never keep a suspended/delisted ETF counted as flat/underwater or selectable.
- For K-lines, the final bar is only valid after 16:15 (`DAILY_FINAL_TIME`); earlier bars are intraday snapshots and must be overwritten.

## Frontend

- 内部策略 ID 始终是 `core` / `gated` / `defense`；界面展示统一为 `进攻策略` / `年线限制` / `防御策略`，不要在前端另起名称。
- Routes (`src/App.tsx`): 一级导航为 首页 `/`、宏观总览 `/macro`、策略 `/strategy/*`、因子说明 `/factors`、市场课 `/lessons`、运维（下拉：`/etfs` 标的清单、`/jobs` 数据任务、`/schedules` 定时任务、`/architecture` 数据架构）。策略子路由为 `/strategy/today` (three strategies at once), `/strategy/trades` (strategy filter in `?strategy=core|gated|defense`), `/strategy/backtest` (three strategies + HS300); `/etf/:code` is the ETF detail. `/strategy/live` and `/daily?tab=...` redirect to the new routes.
- `src/pages/StrategyExecution.tsx` owns only the tabs (今日 / 交易记录 / 策略对比); there is no global strategy switcher. `TodayPanel`, `TradesPanel`, `BacktestPanel` are the three views.
- `src/pages/MacroOverview.tsx` reads `/api/macro/overview`: HS300 K-line + MA250 (background tinted green above MA250 / red below, i.e. safe/danger), breadth60 history, a four-regime chart (dual axes: left = MA250 gap centered on 0, right = actual breadth60 centered on the 30% threshold, with the 30% center line labelled at the far right; red=danger, blue=sentiment, orange=recovery, green=normal), and the current MA60 water-level ETF heatmap/table with a 水上/水下/全部 switch (red above, green below, intensity = distance from MA60; below-water rows sorted weakest first). Default range is full history (2015+). The three charts are linked with `echarts.connect`; all dataZoom components share the same index (hidden sliders on K-line/breadth) so the visible slider works. Hovering any chart syncs the axis crosshair/tooltips to the same date via a zrender `mousemove` + `convertFromPixel` handler that dispatches `updateAxisPointer` to the other charts (`seriesIndex: 0` must stay a data series, so background markArea series are last). It is a factor dashboard only; it must not show strategy holdings or trade decisions.
`/api/macro/live` returns a `provisional` row built from today’s intraday points + last 249 settled HS300 closes; the page merges it into the chart history (same date replaces, new date appends) on the 60s live poll, so the K-line/breadth/regime/daily-updown charts move intraday. It is labeled 今日估算 and never written to `fact_macro_daily`. Before 09:15 (and on non-trading days) when today has no samples, the endpoint returns the previous trading day's intraday series with `is_previous=true` and `provisional=null`; the Today card labels it 上一交易日. The intraday breadth card itself belongs to TodayPanel, not MacroOverview.
- `src/pages/Schedules.tsx` reads `/api/data/schedules`: task definitions/logic/affected tables come from `pipelines/refresh/scheduler.SCHEDULE_SPECS`, runtime state and next-run countdown are enriched by `pages/jobs/router.build_schedules`. It also lists browser-only polling separately; it must not duplicate scheduler definitions in the page.
- `src/pages/MarketLessons.tsx` is the static 市场课 page (`/lessons`): three real-history lessons (下跌 / 空仓 / 反复拉扯) rendered from `frontend/public/lessons/hs300.json`, a date-stamped teaching snapshot. It calls no API and must not be used as a fact source or to recompute strategy state; labels follow 进攻策略 / 年线限制 / 防御策略.
- `TodayPanel` uses `/api/strategies/overview` plus, during trading, `/api/dailypick/live` + `/live/ranking`; outside trading it falls back to the latest close `/api/dailypick/days/{date}/screen`. It also shows the `/api/dailypick/defense` ranking and `/api/etfs/quotes` prices. Page order is `TodayDashboard` → `TodayOperationsCard` → `TodayHoldingsCard` → the two ranking cards.
- `TodayDashboard` owns the single 今日看板 card: status/clock + merged macro metrics + intraday breadth chart + settled market temperature. Breadth60 and 沪深300 show the intraday/previous-session value as primary with the settled close as secondary; live up/down/median appears once; temperature is latest-settled only. The intraday endpoint is `/api/macro/live`.
- `TodayOperationsCard` is the single action/plan surface: it renders the backend `strategy.action` status, the latest node's `plan.hold/buy/sell` (including executed actions; `pending` means the daily ledger has not advanced, not that orders are unfilled), and the core live plan as 盘中预估. For a node plan each sell/buy row shows the weight, close price and **that ETF's own decision-day move** (`day_return`, not the strategy's holding return), followed by the post-swap `hold + trim + buy` basket and `effective_date`; the label is 收盘已换仓 / 下一交易日开盘生效. The plan must be built from the atomic `strategy_trade_ledger`, not the node `strategy_trade` hold flag: defense inverse-vol reweights a retained name (e.g. 515450 14.6%→13.7%) as a `trim`, and calling it hold makes the new weights look unexplained. The live plan must use the `actions` from `/api/dailypick/live/ranking` (the same `_compute` snapshot as the ranking rows), not the 60-second `/api/dailypick/live` actions, otherwise the ranking and suggested rebalance disagree; `/live` actions are only a fallback while the ranking payload is loading. Defense normal collapses to “沿用进攻策略”; defense trigger/lock/recover use the backend action labels. `TodayHoldingsCard` is the single holdings surface: when `as_of` is the current day or `clock.preopen` (last close → next trading day 09:30) it renders `today_holdings` (start-of-day positions that earned that session's return) with `today_day_return/today_node_return`; otherwise it renders the post-close ledger `holdings`. The post-close target after a node is shown in the operations/ranking cards and takes effect at the next open; the holdings card must not attribute the session's return to the already-swapped basket. Post-close `holdings` are enriched with the latest strategy node (`latest_node`) while `today_holdings` use the daily state's in-force node; ranking-card node labels/node ranks must use `latest_node`, otherwise a just-bought name shows no node rank and the defense card says the old node. It does not repeat action text.
- Today countdown/progress is server-clock anchored, not browser-clock: `TodayDashboard` shows the breadth sampling bar from `/api/macro/live` (`sample_interval_sec`, `last/next_sample_at_ms`, `sampling_active`; 15s polling while sampling), `TodayOperationsCard` shows the next-node decision-close countdown from `overview.next_node_at_ms` plus `node_cycle_day/node_cycle_length` (15:00 is the decision close; 18:30 materializes it), and `CoreRankingCard` shows the ranking refresh phase/countdown from `/api/dailypick/live/ranking` (`computed_at_ms`, `expires_at_ms`, `ttl_sec`) and `/live/refresh/status` (`phase`, `phase_index`, `elapsed_ms`). These dynamic `server_now_ms` fields are injected at the router/response boundary, never stored in `api_read_model`/preview caches.
- `StrategyRankingCard` is the shared shell for `CoreRankingCard` / `DefenseRankingCard`: same title/meta, search, current-holding chips, `下一节点预览` (预计买入/预计卖出), pagination, expandable factor/K-line detail, and shared prefix columns `排名 / 代码 / 名称 / 策略分 / 今日涨跌 / 状态 / 排名变化`. The core preview is server-computed: live ranking payload carries `actions`/`held`/`target` from the same `_compute` snapshot as `rows`; the close screen payload carries `preview` computed by `rebalance.rebalance`. The frontend must not derive buy/sell from ranks except as a legacy fallback for an old payload. 排名变化 is the previous trading day's rank → today's rank and renders for every row that has both (not only holdings): the close screen attaches `prev_rank` from the previous day's screen snapshot (`cache.previous_ranks`, a version- and regenerated_at-tolerant read: the next day's close chain may rebuild yesterday's daily record, but the historical rank must not turn into `—`), the live ranking from `_attach_prev_ranks`, and `/api/dailypick/defense` from `defense.build_at_cached` of the previous trading day; a missing previous rank shows `—` when the previous snapshot is unavailable, or 「昨未入池」 when `prev_rank_available=true` but the code was outside yesterday's pool. This column is deliberately independent of the buy node. Strategy-specific columns (core 节点涨跌; defense 下跌捕获/下跌超额) remain. The defense status column uses `candidate.status_kind` (`selected` / `top3_full` / `ma60_below` / `corr`) to render 入选 / 满额 / 水下 / 相关 with the full reason in the tooltip; do not collapse every non-selected row into 「跳过」. The two cards sit side-by-side only at `xxl` (≥1600px) and stack below that, so the defense 下跌捕获/下跌超额 columns stay inside the card at 1440/1710; column widths are compact (name ellipsis, status `跳过` with full tooltip). Core held rows and defense current holdings are always kept visible; defense rank changes render for all rows only in defense-active state, where `prev_rank` is a defense rank. Market temperature no longer reads `/api/macro/live/summary` on this page; manual live refresh is still polled via `/api/dailypick/live/refresh/status`. The Today view intentionally shows only core + defense; gated (MA250 cash) remains in Trades/Compare as a historical benchmark and is still computed by the backend.
- `TradesPanel` defaults to `LedgerTradesPanel`: week/month comparison from `/api/strategies/ledger`; expanded rows show three side-by-side strategy columns, each with period return, ending holdings and close-rebalance trades (all sells/buys at decision close). Single-strategy shows decision segments from `/{id}/ledger` with daily positions and trade rows. `?view=detail` keeps the old per-strategy `/nodes` + defense `/events` node comparison, execution table and K-lines; each node row shows the ledger NAV at segment start → end (core/gated/defense), and the expanded core detail adds a NAV strip plus node-rank → next-node-rank, rank change and period return for holdings/top20; the top20 table mirrors the holdings columns with node-close/end-close prices and the same K-line/factor expansion. A midweek defense trigger is one `周中触发` row. Since v7 core/gated do not trade on defense triggers and do not write overrides; the row carries their previous node holdings (no duplicate `节点` row). Its defense tab is a dedicated trigger card: macro conditions (breadth60/threshold/MA250), defense NAV/return, sells-vs-defense-buys split, holdings with defense metrics/K-line, and a collapsible candidate top10; conditions and NAV come from the event payload (instant), metrics from the historical defense basket query. Rank end uses `pre_rank` (same core candidate pool), never the full-universe `core_rank` of sell rows. The latest ongoing node marks each holding to the latest close (`mark_date`/`mark_price`) even before a sell or next node; `卖出` stays 持有中, and the interval return is labeled 本段至今. Historical nodes keep realized segment returns. `?strategy=` and `?group=week|month` are URL-persisted.
- `/api/strategies/compare` returns an aligned macro series, per-strategy daily state/holdings/day returns, and defense selection metrics. The compare chart has a top macro grid (MA250 gap + breadth60), then NAV and drawdown grids; backgrounds encode four regimes (green=both fine, orange=MA250 below only, blue=breadth60<30% only, red=both bad). The tooltip lists each strategy's ETFs, single-day moves, portfolio weighted move and (for defense) trigger conditions/selection rationale.
- `/api/strategies/compare` is cached in `api_read_model` by normalized `start/end` (at most 20 ranges; all read models share `app_meta.data_revision`, bumped by `strategy_ledger.rebuild`). `/compare/meta` returns `as_of` + that revision for diagnostics. The frontend reads `/compare` directly through React Query; there is no IndexedDB compare cache and no browser-side cache-clear button.
- `/api/strategies/{id}/ledger` and `/api/strategies/{id}/nodes` are also `api_read_model` read-through caches keyed by strategy + range (20 ranges/strategy). `POST /api/architecture/read-model/clear?prefix=strategies/…` clears cache only; `/architecture` has a「清空读模型缓存」button. The initial JS is route/tab code-split (`React.lazy` for pages and Trades/Backtest panels), so the entry chunk is no longer the 2.6MB monolith.
- `/architecture` reads `/api/architecture`, whose canonical spec lives in `backend/pages/architecture/spec.py`: tables (layer/source/producers), APIs (reads/writes), pages (APIs), and pipelines (step-level reads/algorithm/writes). Each table also carries `role` (`raw` / `fact` / `read_model` / `legacy`) plus `canonical` / `overlaps` / `replacement` for duplicate tracking; only `read_model` tables may be treated as disposable cache. `tests/test_architecture.py` enforces that every SQLite table, page route and API reference stays covered. Add new tables/APIs/pages there when changing the data flow.
- `GET /api/strategies/overview` is the first read-model pilot: outside trading it reads `api_read_model` (`keywords: strategies/overview`), built on miss by `_overview_payload`; during trading it keeps the live path uncached. `app_meta.data_revision` is bumped by `strategy_ledger.rebuild` (`read_model.bump_read_models`, which also clears stale cache rows); clearing `api_read_model` is safe and rebuildable, never clear facts/ledger. When the overview payload shape changes (e.g. new `today_holdings` fields), clear the `strategies/overview` prefix on deploy: a code change does not bump `data_revision`, so the old cached payload would otherwise survive until the next ledger rebuild.
- API types in `src/api/types/`; fetch functions in `src/api/client.ts`; React Query hooks in `src/hooks/`; query keys are `['daily', ...]` and `['strategy', ...]` (plus `strategy/overview` and `strategy/compare`).
- Reuse `src/components/common/format.ts` (`fmtPct`, `fmtSignedPct`, `fmtNum`, `returnColor`) so units stay consistent.
- The frontend must not recompute strategy state or returns. If a column lacks a field, add it to the API instead of deriving it in the page.
- `VITE_APP_BASE` supports subpath deployment; `vite.config.ts` proxies `/api` to port 8003.
- Mobile (`<768px`): the header collapses to a Drawer nav in `App.tsx`; `.app-content` and card heads wrap, card extras stack below titles, and wide tables stay inside their own horizontal scroll containers. Macro/compare charts use compact heights, scroll legends and hidden duplicated axis names; Trades uses period cards instead of the 1000px ledger table; ETF/Jobs stats use 2-column grids. Keep page-level overflow at 0 at 360/390/768/1440.
- Data maintenance (rebuild nodes / daily records) lives on `/jobs`, not on the strategy pages.

## Data and refresh

- Runtime DB: `~/.dailyscope/dailyscope.db` (SQLite WAL). `DAILYSCOPE_HOME` relocates the whole data directory.
- Production ECS is 1C2G: never run a full-history rebuild (`core_backfill.rebuild(full=True)`, full `strategy_sync.sync_all`) directly there. Compute on a local/shadow copy of the production DB and ship only derived tables; production chains must stay incremental.
- Full rebuild runbook: `backend/scripts/prod_shadow.py snapshot|rebuild|export|import` (or `all --yes`); details in `docs/operations/prod-shadow-rebuild.md`. It snapshots production via SQLite backup, computes locally, and imports only derived tables transactionally with a production DB backup and read-model invalidation.
- `backend/seed/*.csv.gz` + `manifest.json` are cold-start snapshots, loaded only into empty tables; then incremental fetches fill the rest.
- `close_chain` and `shares_chain` start with `refresh_etf_list`: new codes are upserted as `active` and then receive full daily history from `backfill_daily`; codes absent from a successful full list snapshot for more than 14 days are marked `delisted` (history kept, excluded from active backfills). `etfs` also stores `last_seen_at` / `delisted_at`; `/api/etfs` exposes the status and the ETF 清单 page can filter 退市.
- Scheduler slots: 00:20 shares chain (T+1 shares), 18:30 close chain, 22:30 late chain (waits for CSIndex publication). Both chains end with `analytics_backfill.rebuild_macro` + `strategy_sync.sync_all`, which rebuilds L2 macro, L3 node decisions and the daily ledger, so Today/Trades/Compare stay on one fact source. Manual jobs still exist and are authoritative; every step is idempotent and failures retry with cooldown. On process restart, stale slots more than 6 hours old are normally marked done; however, before 18:30 on weekdays and on weekends, if the last finalized trading day has no `fitted_daily_summary` (or its core node has no `fitted_core_pick`), the scheduler runs a close-chain catch-up immediately (10-minute cooldown). This prevents Friday open from showing the previous node when Thursday's close chain missed. Strategy node sync clears only node read models, leaving daily ledger/nav/week-month rows readable until the rebuild replaces them atomically.
- The production chains are windowed, not full-history: each chain computes `since` = earliest missing daily record / core node and passes it down. `core_backfill.rebuild(start=since)` only scores/writes nodes from `since` (it resumes `held` from the last decision and falls back to the 2015 anchor only for an empty DB, missing predecessor, or stale rule); `rebuild_macro(start=since)` loads only a 320-trading-day lookback; `strategy_sync.sync_all(since=since)` rebuilds defense from the prior `strategy_state`/holding and leaves earlier defense nodes intact. Core/gated node projection and `strategy_ledger.rebuild` still rebuild fully (they are cheap, seconds); the expensive full-history core scoring, macro pivot and defense basket walk no longer happen on every chain.
- `/api/data/schedules` exposes the canonical `SCHEDULE_SPECS` (task purpose/steps/affected tables) plus per-slot `next_run` and runtime state for the 运维 → 定时任务 page. The 5-day core rebalance is shown as `core_cycle`: it is not an independent timer; close/shares chains detect and rebuild it.
- Refresh chains run in a `spawn` child process (`pipelines/refresh/scheduler._chain_subprocess`) so pandas/ledger rebuilds do not share the API process's GIL; stages and the result are relayed over a queue. If the child cannot import and report ready within 60s, the scheduler falls back to the in-process path.
- All upserts must be non-destructive (do not overwrite existing fields with NULL); backfills must be safe to re-run for the same `signal_date`.

## Coding conventions and gotchas

- Python 3.9: use `from __future__ import annotations`. FastAPI endpoints must use `Optional[...]` with `# noqa: UP045`; pydantic v2 cannot resolve `X | None` at runtime on 3.9.
- `ruff` line length 120. `mypy` has `disallow_untyped_defs`. Domain code must not import FastAPI or SQLite.
- `ruff format --check .` and `mypy .` are not currently clean (12 files would be reformatted; 12 mypy errors in `pipelines/build/macro_facts.py`, `legacy/migration/strategy_backfill.py`, `domains/strategy/defense.py`, `tests/test_daily_records.py`). Treat that as pre-existing baseline, not something to fix inside an unrelated change.
- TypeScript is strict with `noUnusedLocals` / `noUnusedParameters`; unused variables fail `npm run build`.
- Do not commit static JSON/data snapshots as a production fact source, do not hardcode "latest dates" in pages, and do not claim a strategy change is validated from static data alone.

## Definition of done

- Add at least one failing domain fixture / API contract / frontend field assertion before changing behavior.
- Domain invariants and segment boundaries have tests; API time ranges (`return_end`, `segment_start/end`) are asserted.
- Page fields match the API; K-line start/end equals segment start/end; empty, loading, and error states are visible; every control is exercised once.
- Report actual evidence: commands run, test counts, real output, and commit.
