# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repository is

Pentad is the data-dictionary and allweather daily-review app: a FastAPI/SQLite backend that generates and serves market facts, plus a React/antd/ECharts frontend for browsing them. The only strategy engine is **allweather** (settled daily state, NAV, holdings and trade ledger, plus an intraday read-only preview). The "attack/defense" rankings are ranking facts used by the dictionary and allweather, not separate strategies.

## 二级市场冷酷准则（最高原则，优先于一切技术细节与叙事）

执行任何研究、因子挖掘、回测、策略判断或前端决策前，先按此准绳。不做功能化，不美化，不加叙事。

1. **唯一标准**：一切事件最终只折算为对股价/二级持股人净回报的“利好”或“利空”。产业长期、GDP、政策口号、技术愿景若不能变成每股现金流、分红/回购注销，或净需求/净供给改善，不构成持有理由；等改善真实发生后再算。
2. **融资市默认**：A股默认处于 `financing_market = 1`（二级抽血）状态。只有以下硬条件**全部同时满足**，且连续至少3年、跨越至少一轮完整牛熊，才可翻转为0；任何一项不满足即维持抽血状态，无部分得分、无情绪豁免：
   - **退市常态化**：年度退市率≥3%，滚动5年退市家数≥IPO家数，重大违法强制退市成为常规；
   - **股东回报**：全市场（现金分红+注销式回购净额）/净利润≥50%且连续5年，年度净股东回报为正；
   - **融资不再周期抽血**：滚动5年（IPO+再融资）/总市值≤约2%/年，发行节奏不随指数涨跌做逆周期窗口指导；滚动5年（融资+减持）≤（分红+注销回购）；
   - **造假惩罚**：罚款≥违法所得/投资者损失5–10倍，责任人刑责与市场禁入，中介连带赔偿；
   - **回购注销**：注销式回购/净利润≥20%或/总市值≥1%/年，注销式回购占全部回购≥50%；
   - **减持/再融资约束**：控股股东减持与分红比例、破发/破净、盈利记录硬挂钩，违规减持重罚；
   - **投资者赔偿与披露**：集体诉讼/先行赔付可执行，重大造假有实质赔偿。
3. **政策与人性**：不用阴谋论，但把“先让老百姓苦一苦”作为可检验的政策反应函数：上涨时是否加速融资/减持，下跌时是否只做交易端托底而不改供给与回报机制。只用资金流、份额、发行、减持、定增、回购、退市、处罚等行为痕迹验证；不以宏观叙事替代证据，不道德化，只研究激励与暴露。
4. **博弈与因子来源**：从持有者、融资者、中介、政策端的贪婪、恐惧、排名考核与约束出发，找其可观测暴露（新发基金、ETF份额、减持、解禁、定增、再融资、回购注销、持仓变化等），再推导价格影响。不把量价直接当成“庄家拉升”，不编不可证伪的动机故事。
5. **研究验收**：
   - 母 agent 提出机制后，必须用独立 clean-room（只给截断历史数据）冻结规则与参数，再做因果截断测试和完整样本 OOS；验证核心机制复现，不只看某组参数；
   - 以 Sharpe 和 Calmar 作为核心风险调整准绳，但必须同时检查 CAGR、最大回撤、换手与成本、容量/最小资金、分年度/分市况与参数邻域稳健性；禁止单看收益率或单看回撤，禁止为单一指标过度减仓。
6. **最终判断保持冷酷**：在融资市七项硬条件全绿并跨周期之前，所有脉冲式利好只当交易性反弹，不当制度性反转；不给任何叙事、行业情怀或政策口号支付溢价。

### 心理动机矩阵（自身执行约束）

本质上都是心理动机，但针对不同角色、不同行为；研究任何因子/策略时不得只看价格或量价，必须先拆解以下三类：

- **同理心——散户与群体心理底层**：用人的欲望、恐惧、损失厌恶、回本冲动、追热点、从众、排名考核去理解交易，而不是把价格当原因；观察情绪与群羊行为的痕迹（申购、份额、换手、发行、题材集中度等）。同时把政策发行者当作有自身目标与约束的参与者，分析其深层动机和真实反应函数，不停留在宏观叙事。
- **博弈——准备跑路的资金与供给方**：多重角色有不同形态的暴露；重点挖掘减持、解禁、定增、再融资、新发基金、大股东/机构退出、质押等“跑路/转嫁”行为及其暴露。任何利好都要先问：谁借这个利好出货、供给冲击何时落地。
- **上升动机——持股者与资金方的贪婪和忌讳**：从持股者、基金、市值管理方的贪婪、排名/规模/考核压力与监管、解禁、抽血、流动性等忌讳出发，推演其可能采取的拉升方法、吸引接力的路径及可观测暴露（资金流、份额、成交、公告、基金发行、题材扩散），据此推断因子有效性的真实来源；不把量价直接等同于坐庄，不编造不可证伪的动机故事。

## Commands

### Backend (Python 3.9; run from `backend/`)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --port 8003
```

Startup creates all schemas, starts the TaskRunner worker, and (unless `PENTAD_ENABLE_SCHEDULER=0`) starts the scheduler thread. The scheduler runs ETF-list refresh, daily auto-classification of unclassified active ETFs, calendar, shares, intraday snapshot, and after-close settlement jobs; all work goes through `application/` use cases.

```bash
# lint / test
.venv/bin/ruff check .
.venv/bin/python -m pytest -q

# single test
.venv/bin/python -m pytest tests/test_smoke.py::test_schemas_and_calendar_queries -q

# seed snapshot
.venv/bin/python scripts/build_seed.py --src ../data/dailyscope.db
.venv/bin/python scripts/restore_seed.py

# read-only / no background jobs
PENTAD_ENABLE_SCHEDULER=0 .venv/bin/python -m uvicorn app.main:app --port 8003
```

`pytest.ini` sets `pythonpath = .`; tests must be run from `backend/`. `tests/conftest.py` points `PENTAD_HOME` at a temp directory, so tests never touch the network or the local `data/` snapshot. There is no frontend test runner configured.

### Frontend (Node 18+; run from `frontend/`)

```bash
npm install
npm run dev      # http://127.0.0.1:5177, /api proxied to 127.0.0.1:8003
npm run lint
npm run build    # tsc && vite build
VITE_APP_BASE=/pentad/ npm run build   # subpath deployment
```

### Data location

`PENTAD_HOME` (fallback `DAILYSCOPE_HOME`) defaults to `<repo>/data`; the SQLite DB is `<PENTAD_HOME>/dailyscope.db`. The repo may contain a ~779 MB production snapshot locally for cold start; `data/*.db*` is gitignored and must be copied separately.

`backend/seed/` is the tracked source-only snapshot (gzip CSV + manifest, currently 16 tables / ~40 MB, cutoff 2026-12-18): ETF list, classification metadata options/board links/industry exposures, ETF daily/shares/share-scale/adjust events, calendar/index daily, and `app_meta`; derived macro facts, split facts, rankings and allweather daily tables are deliberately excluded and must be rebuilt by the NumPy tasks. `RebuildAllData` defaults to `use_seed=true`: it restores source tables into empty tables (on a fresh DB, auto-seeded metadata tables `app_meta`, category/industry/board options and board links are replaced by seed contents), skips online fetching when the seed covers the requested end date, and when derived tables are empty rebuilds macro → rankings → allweather over `[start, end]` with the NumPy tasks. If seed cutoff is earlier than the requested end, it increments source data after cutoff first, then rebuilds derived from the cutoff (full range when derived tables are empty). Regenerate the seed from a current DB with `scripts/build_seed.py`; restore it with `scripts/restore_seed.py`.

## Architecture

### Backend module boundaries

The backend is layered. Keep these directions:

- `finance/` is the internal financial implementation: market data, macro, rankings, allweather engine, today snapshots. It must not import `application/`, `api/`, or `scheduler/`.
- `application/` is grouped by responsibility: `commands/` holds write/refresh use cases (`RefreshCalendar`, `RefreshEtfList`, `AutoClassifyNewEtfs`, `ManageEtfClassification`, `BackfillShares`, `SettleTradingDay`, `CaptureIntradaySnapshot`, `RebuildAllData`), `queries/` holds read-only models (`today/` package with `common`, `status`, `macro`, `rankings`, `allweather`, `segment`; plus `today_rebalance.py`, `today_overview.py`, `records.py`, `etf_category_config.py`), `runtime/` holds `tasks.py` (TaskRunner), `watermarks.py` and `status.py`, `seed/` holds warm-start snapshot build/restore (`SeedStore`, `build`), and `agent/` holds the embedded ETF-classification Agent (prompt bundle, DeepSeek provider, chat/apply service; key only per-request or env fallback—`DEEPSEEK_API_KEY` / `PENTAD_AGENT_API_KEY` or a private env file loaded at startup—never persisted/logged).
- `scheduler/` is only timing: `plan.py` decides what is due, `loop.py` submits jobs to the TaskRunner. It must not import `finance/` internals.
- `api/routers/` is HTTP, split into `dictionary/` (data-dictionary resources: calendar/etfs/macro/rankings/allweather; `dictionary/etfs.py` also exposes classification metadata/association CRUD and Agent chat/apply, which call `ManageEtfClassification` / `CategoryAgentService`), `pages/` (today/records page read models) and `ops/` (status/schedule/manual triggers): parse params, call application use cases for writes and `finance/*` read models for read-only queries, return JSON.
- Only `app/composition.py` wires the layers. `ensure_schemas()` order is core → calendar → finance → allweather → today → ops.
- In-process services are still module-level singletons (`get_*_api()`); the application layer injects them into use cases.

### Data layers

- **L1 market data** (`finance/marketdata`): `etfs`, `etf_daily` (qfq `close` plus `raw_close`), `etf_shares`, `index_daily`, plus share-scale and adjustment-event tables. ETF classification metadata is live in `etf_category_option` / `etf_industry_option` / `etf_board_option` / `etf_board_industry_link` (seeded once from code defaults); classification and exposure writes go through `repositories/classification_admin.py` (`ManageEtfClassification`), and static CSVs only seed missing codes/exposures. External sources are Tencent/Sina K-line and quotes, CSIndex for index history, and akshare for ETF list/shares.
- **L2 macro facts** (`finance/macro`): `fact_macro_daily` (breadth60, HS300 vs MA250, risk condition, up/down stats), `fact_macro_breadth` (per-ETF MA59 rows), and objective ETF share-split facts `fact_macro_split_daily` (daily event/ETF counts + ratio aggregates + rolling 20-trading-day event/ETF counts) and `fact_macro_split_event` (per-event code/name/ratio), derived from L1 only. Split facts use `etf_share_scale(method='split', ratio>1)` only (no flow, no classification/strategy judgment), are rebuilt by both macro rebuild paths, and rank T-1 availability; `MacroPage` shows daily/20d counts with expandable event details, and the macro daily-trend chart includes a rolling-20-day split-ETF panel (hover summary of 20d count/events/day count/max ratio).
- **L4 rankings** (`finance/rankings`): `ranking_run` (one status slot per strategy/day, even when empty), `ranking_daily` (score/rank/status), `ranking_detail_daily` (zlib-compressed JSON factor details). Every row carries `rule_version`, `qfq_revision`, `data_through`, `shares_through`; consumers validate these before trusting a run. Attack v13 (`core8-t1-v13`) adds a split-risk penalty and a market-level split fact factor: `etf_category.industry` maps industry-theme ETFs and `etf_category.board` (`star | chinext | star_chinext`) records board affiliation for broad/industry_theme/style/other ETFs (bond/cross_border excluded; industry/style affiliation is display/filter only); only `category='broad'` ETFs participate in the board penalty; `split_risk.py` (pure rules) + `split_risk_data.py` (SQLite adapter) detect hot pre-runup splits (`etf_share_scale.method='split' AND ratio>1`), exclude single-manager cross-industry batches, bear-market splits and unclassified/other industries, and industry-theme ETFs are matched by multi-industry exposure weights (`etf_industry_exposure`, seeded from CSV `etf_industry_exposures_static.csv` and editable in UI/Agent, threshold 0.30 on maximum active-industry exposure, one fixed 0.20 deduction at most once) for T+1..T+40 trading days; small-board broad ETFs (`category='broad'`, `board` in `star|chinext|star_chinext`) whose linked industries (from DB `etf_board_industry_link`, seeded from `BOARD_LINKED_INDUSTRIES` and editable in UI) are active get a fixed 0.20 deduction (`board_split_penalty` row); large broad ETFs (CSI 300/500/1000/A500 etc., no board) do not participate; industry takes precedence and penalties do not stack. Details include industry/board labels and split kind/penalty, plus split active windows (`active_from/active_until/remaining_days`) and bear-cleared explanation (`split_risk.status=active|bear_cleared|none`, top-level `split_risk_day`); the daily-ranking page shows a day-level split factor panel, per-row split status tags, and expanded windows. Explicit detail additions do not change scoring. In addition, attack ranking reads the precomputed `fact_macro_split_daily` row strictly before the signal day (T-1 availability) and appends an explicit `market_split_breadth_20d` factor row with a uniform market-level deduction `min(split_etf_count_20d * 0.01, 0.10)`; because it is identical across candidates it changes total scores and leaves same-day relative rank unchanged (recorded in detail as `market_split`, read by both single-day `build_attack_day` and NumPy ranking tasks, never by scanning raw ETF events). The A-share equity pool used by macro breadth, attack candidates and defense selection is one shared predicate: `finance/universe.py::is_equity_etf(fund_type, category, name)` requires `fund_type='指数型-股票'` and `etf_category.category not in ('cross_border','bond')` (equity `other` stays in; only unclassified codes fall back to the legacy name regex), fed by `load_etf_meta(conn)` which LEFT JOINs `etf_category`; `is_defensive_equity` / `is_a_share_equity` are compat aliases. Defense ranking rules, raw data and `theme_share_growth20` are otherwise unchanged.
- 份额拆分完整规则与执行说明（事实层、`split_risk`、`split_consensus`、进攻排名/全天候执行分工）见 `docs/share-split-rules.md`。
- **Allweather** (`finance/allweather`): `allweather_state_daily`, `allweather_position_daily`, `allweather_pnl_daily`, `allweather_trade_ledger`, keyed by trading date. The previous day's state is the checkpoint for the next day. Three companion strategies are rebuilt/appended alongside it into `strategy_state_daily`, `strategy_position_daily`, `strategy_pnl_daily`, `strategy_trade_ledger` keyed by `(strategy, date)`: `pure_attack` forces the macro regime to bull (always attack after the first allowed-entry node; keeps overlay/theme/split_clean/v8 consensus protection), `pure_defense` forces bear (always defense; 40/60 inverse-vol + treasury), and `attack_cash` (牛攻熊空) injects the raw danger-quadrant policy `raw_danger_regime` (risk_condition=True is bear, no panic-exhaustion exemption) with `bear_target=CASH`: attack in bull, liquidate to cash on bull→bear, stay cash in bear, re-enter on an even allow-entry day; it never enters defense. All three expose actual macro fields for display, store `rule_version=ALLWEATHER_RULE_VERSION`, share `allweather_history_revision`, and are written by daily `run_day_if_stale` / NumPy range rebuilds. `pure_attack`, `pure_defense` and `attack_cash` are all computed in the 60s intraday snapshot (`pure_attack_preview` / `pure_defense_preview` / `attack_cash_preview`) from the same quote/ranking batch using `step_peer_day` (forced regime, actual macro displayed). Records API: `/api/records/overview` attaches `pure_attack_nav` / `pure_defense_nav` / `attack_cash_nav`, `/api/records/strategies/{pure_attack|pure_defense|attack_cash}` returns full peer rows/pnl for the records segment tabs, and `/api/allweather/days/{date}?strategy=...` returns peer day detail.
- **Today** (`finance/today`): `today_day` / `today_snapshot` (compressed JSON snapshots) and `fact_macro_intraday` (15-second sampling points).
- **ETF flow fact (exploratory)** (`finance/marketdata/flows.py`): `etf_flow_daily` (date/code/category/delta_shares_yi/price/amt_yi/split_adj) materializes **broad-based-only** (`category='broad'`; all other categories are excluded at compute time and never stored) per-ETF daily primary-market net creation = Δshares × raw close, restoring `etf_share_scale(method='split')` jumps (split ≠ subscription) and excluding each fund's first shares row (IPO raising ≠ flow). Single writer `RefreshEtfFlows` (manual TaskRunner only, incremental from stored max date, `full=true` clears the table then rebuilds); read models drop the category dimension; `cost_and_chips(code, start, end)` reverse-derives a single broad ETF's moving-weighted-average estimated cost line (price vs cost → trapped/underwater = defend, far above cost = distribution trigger, matching the observed 2026-01 sell at +20~27%) and its accumulation chip distribution (price-bucketed net creations, outflows decayed proportionally) surfaced as `GET /api/flows/cost/{code}` and rendered in the `/flows` "宽基成本与筹码动线" panel (flagship ETF selector, dual cost/price line + chip histogram with current-price bucket highlighted). Feeds the `/flows` page only — no ranking/strategy consumer reads it. 设计/方法/研究发现/待优化项见 `docs/etf-flow-monitor.md`（含指数合并成本线口径、比例削减修复、国家队仓位周期数据）。 Regression-tested in `tests/test_etf_flows.py`; the same 口径 underpins `scripts/research_market_flows.py` (national-team flow findings: 2023-12~2024-02 and 2024-07~09 accumulation, 2026-01 −1.0 万亿 distribution at highs, 2026-10~12 re-accumulation).
- **Ops** (`core/pipeline_schema.py`): `pipeline_watermark` and `ops_task_run` for the data loop.

### Data generation and scheduling

The backend closes the data loop itself:

- **Independent timers**: ETF list refresh at 00:05 daily; auto-classification of active ETFs still lacking an `etf_category` row at 00:20 daily (after the list refresh; no model call when none are missing, failed retries cool down 30 min; only target new codes' `set_classification`/`set_exposures` can be written through the same Agent validation path, existing classifications are never overwritten, board-link metadata is never auto-changed); calendar refresh at 00:10 daily; shares backfill at 00:10 for the previous trading day (T+1). These are separate from the main chain.
- **Intraday snapshot**: every 60s in trading sessions; one quote batch feeds macro, attack/defense rankings and strategy previews (allweather + pure_attack + pure_defense + attack_cash) with the same `quote_as_of`; writes `today_snapshot` / `fact_macro_intraday` only.
- **After-close official**: 18:30 and 22:30 on trading days; final ETF/index → adjustment audit → macro → rankings → allweather append/upsert. Daily ETF close uses a batch realtime-quote fast path after 16:15, and also when backfilling the previous trading day before 09:15 the next morning or on non-trading days (`_can_use_quote_close`) (one quote batch writes the target day's OHLCV for all active codes; latest qfq close equals raw close; falls back to per-code K-line when the quote date doesn't match the target day); only codes whose quote `prev_close` differs from the stored prior close (cash dividend/split) fetch a qfq overlap window to infer/apply the adjustment event; codes without history fall back to K-line backfill.
- **Rebuild**: manual only (`POST /api/ops/rebuild` or the Ops page), never scheduled.
- `TaskRunner` executes one task at a time; `scheduler/plan.py` only decides what is due. `PENTAD_ENABLE_SCHEDULER=0` disables timers; `scheduler.lock` prevents duplicate schedulers across processes.

The design distinction between full rebuild, daily official, intraday snapshot, and append/upsert is documented in `docs/data-pipeline.md`; the allweather state machine and its three run modes are specified in `docs/allweather-rules.md`; the intraday decision-branch rehearsal (engine matrix + copy-DB pipeline + UI screenshots) is documented in `docs/rehearsal-sop.md` (`backend/scripts/rehearsal.py`, `frontend/scripts/rehearsal_ui.cjs`, `backend/tests/test_decision_matrix.py`).

### Allweather engine

Strict three-layer split:

- `engine/` is pure and DB-free. Three-layer separation: macro facts (L1, no strategy view) → calendar nodes (L2) → strategy generation (L3, where bull/bear interpretation lives). `step_day(prev_state, DayFacts, *, bear_target, regime_policy)` is the only entry: mark prior holdings to close → classify regime via the injected strategy-layer policy (default `hysteresis_regime`; `attack_cash` passes `raw_danger_regime` — hysteresis thresholds 35/30 are strategy rules, never macro facts) → decide the attack/defense/cash transition (S6.4.0: 6-trading-day rotation grid with offset 4 from `CORE_ANCHOR`, plus even-day allow-entry nodes for initial buy / defense exit; immediate defense on bear) → update the attack exposure overlay from hs300 20-day realized volatility (`<=20%` → 100%, linear to 20% at `35%`, daily cut 20pp / restore 10pp, T uses T−1 signal, floor 20%) → build target from same-day ranking facts → execute at close. The overlay exposure path is updated daily from the volatility signal, but only applied when a rotation node, even allow-entry node, or split_clean rebalances the attack sleeve: attack target weights are scaled by the current path exposure with the remainder in cash; between nodes no overlay trades occur, so holdings drift naturally and `overlay_adjust` is no longer produced in v4; defense/cash targets are unaffected. In v5 a second market-level structural overlay (`theme_risk_multiplier`, 0.5–1.0) is computed from the 20-trading-day size-weighted share growth of industry/theme ETFs (shares lagged one day, 250-day causal rank, threshold 0.80 → linear cut to 0.50, 3-day smoothing) and multiplied into the attack target scaling at fixed nodes; it does not affect stock selection, defense or the volatility path signal. In v7, a split-clean execution rule is added: when a valid split-risk event's T+1 day is a non-node attack/bull day and any current attack holding carries an active industry/small-board split penalty, the engine triggers an immediate `split_clean` close rebalance using the same overlay-scaled attack target, excluding all penalized codes from both held and ranked candidates (normal TOP5/top15 buffer + refill); rotation/entry nodes are unchanged. `DayFacts` carries `split_trigger` and `split_penalized_codes` computed in the facts layer (batch-preloaded for range runs and per-day for previews). In v8 (`allweather-v8`), an industry overheat + multi-manager split-consensus protection is added: using data through T-1, an industry whose equal-weight index has r60 >= 15% or r120 >= 25% and which has >=3 industry-theme ETFs from >=2 fund managers splitting within the rolling 60 trading days opens a 20-trading-day protection window from the first trigger (episodes within 20 trading days merge; L1 watch only, L2 = this rule); on fixed nodes and `split_clean` target construction, the whole attack target is multiplied by 0.80 and codes with >=30% exposure to an active industry are additionally multiplied by 0.75; ranking, defense and cash targets are untouched. `DayFacts`/`DayResult` carry `split_consensus_active`, `split_consensus_industries`, `split_consensus_affected_codes`, `split_consensus_market_factor`, `split_consensus_industry_factor`; the state table persists active/industries/multipliers. Bear switches are immediate and do not move later nodes; initial buys and defense exits wait for even allow-entry days. All rules are pure functions and round weights to 8 decimals so full rebuilds and resumptions match. Regime: bull unless the danger quadrant (`risk_condition`: HS300 below MA250 and breadth60 < 30%) holds and the 10-day average of up-ETF ratio (`up_ratio_ma10`) clears the panic-exhaustion threshold: >35% when entering defense from attack/cash, and >30% when already in defense (hysteresis band 35/30 to avoid boundary whipsaws); at or below the active threshold the day is treated as non-bear/panic exhaustion, so the engine does not open defense at capitulation lows and only exits defense on an even allow-entry day on deeper panic or when danger clears.
- `data/facts.py` adapts SQLite facts into `DayFacts` and raises `AllWeatherDataError` on inconsistent data (missing date, rule version, row counts, shares timing) instead of continuing with bad inputs.
- `runtime/pipeline.py` enforces checkpoint continuity and refuses runs that start mid-history or truncate existing history. `runtime/preview/` is the intraday preview subpackage: `runner.py` orchestrates `facts.py` (intraday checkpoint + typed `PreviewRequest` → `DayFacts`) → the exact same `step_day` → `payload.py` (typed `PreviewResult`), and never writes official tables; `models.py` defines the frozen dataclasses and keeps dicts only at the `PreviewRequest.from_payloads` / `PreviewResult.to_dict` JSON boundaries. `runtime/official.py` reads settled records.
- Rule version constants (`ALLWEATHER_RULE_VERSION`, `ATTACK_RULE_VERSION`, `DEFENSE_RULE_VERSION`) are persisted with results and validated on read. Bump the relevant constant when changing engine or scoring rules.

### Today API semantics

The Today page is read-only and uses only two section endpoints:
- `GET /api/today` — 60s live overview aggregate: `status` (server time, session, mode `settled | intraday | pending_settlement | carried`, dates, sampling), `calendar` (today's `is_rebalance_day`, `next_rebalance_date`, `trading_days_to_rebalance`, plus `upcoming`: the next up-to-10 trading days each flagged `is_rebalance`/`is_entry` for the Today page mini-calendar — single owner of this metadata; the strip marks only grid-eligible days, never predicts macro; `grid_days` carries the same flags for all trading days from last month through next month for the card's month-calendar view, which also highlights `last_rebalance_date`), `macro` (today's intraday snapshot, else latest settled/carried macro fact; the settled view also passes through `risk_condition` and `hs300.ma250`), `strategy` (`mode=preview` carries the `allweather_preview` payload in `preview`; `mode=official` has `preview=null` and the component reuses `official.data`; the preview payload carries both `positions` (the simulated rebalance target on rebalance days) and `held_positions` / `held_cash_weight` (the pre-rebalance actual holdings marked to intraday prices), so HoldingsCard shows live actual holdings even on rebalance days; preview also passes through `macro_risk_condition`), plus the Today page renders a DecisionPipelineCard between the strategy card and holdings pair that walks the current-state pipeline lane (translation chips: danger quadrant / up10 vs side line 35|30 / grid days; steps highlight the fired reason) and links to the docs decision-pipeline page; `official` (latest official allweather record, date-capped at today, never preview; used by holdings and strategy official fallback), `rebalance` (rebalance section without duplicated calendar fields: on a rebalance day before settlement it reads the scheduled `allweather_preview` snapshot and returns `simulated_today`; after settlement `official_today`; otherwise the latest historical official rebalance; `window.phase` distinguishes `pre_window`, `execution_window` 14:30–15:00, `closed_waiting`, `settled`), and `pure_attack` / `pure_defense` / `attack_cash` (same `strategy`/`official`/`rebalance` shape for the three companion strategies, reading `strategy_*` tables and their own preview snapshots; never mixed with allweather holdings). The read path never computes preview or writes tables; snapshot writes happen only through scheduled intraday capture and official patches only through after-close settlement. The Today page renders allweather holdings/rebalance, then a pure-attack comparison row labeled 强制牛市 with the actual macro regime; both update intraday.
- `GET /api/today/context` — 60s strategy-evidence aggregate: `rankings` (today's intraday ranking snapshots, else latest settled rankings, annotated with held/selected), `segment` (read-only interval stats from the last rebalance day strictly before the latest official day; `latest_day_was_rebalance` describes the latest settled day, not today's calendar node; `mode=closed` when that latest day is a rebalance day else `mode=current`; `by_code` uses qfq close at the segment start/end), and `pure_attack/pure_defense/attack_cash.segment` (same interval shape computed from each peer strategy table).

### Records API

- `GET /api/records/overview?start=&end=` — read-only daily allweather series for the 记录 page. Each row carries state/regime/rebalance/reason (plus `reason_text`), nav/day/segment returns, drawdown, cash/positions, macro inputs (breadth60, HS300 vs MA250, risk condition) and per-day `pnl` (ETF weight/day return/contribution); the response also computes HS300 relative NAV/drawdown from the first row in range and returns `meta` (`latest_date`, `rule_version`, `qfq_revision`, `history_revision`). `history_revision` is bumped by `allweather/data/store.py` when historical state rows are rewritten (not on a normal new-day append or latest-day revision), and the IndexedDB cache clears and refetches when it changes. The 记录 page draws the macro four-quadrant background, strategy/HS300 cumulative NAV and both drawdowns, uses the `pnl` rows for the rich hover card and the segment holdings/contribution list, opens `/api/allweather/days/{date}` for the daily attribution modal, and groups rows into rebalance intervals on the client. Daily rows are persisted in IndexedDB; later visits fetch only the latest ~10 calendar days and fill coverage gaps, recomputing all range-relative fields client-side. Custom start dates can be saved as localStorage shortcuts alongside the 1y/3y/all presets; the end is always the latest settled day. Bear-regime episodes (engine `regime = bear`, not every raw macro danger day) are outlined with dashed boxes and red background inside the NAV chart with lane-packed labels anchored at the bottom of that grid; raw macro danger days that the engine treats as non-bear (panic exhaustion) use a neutral “恐慌出清” background. Adjacent bear runs separated by at most 5 non-bear trading days are merged into one display episode for the dashed boxes, labels and panel grouping (daily `regime` and the per-day background stay unchanged; merged episodes keep actual bear-day count and raw segment count in the panel tooltip/chart tooltip). Episodes longer than 10 trading days always show days and HS300 drawdown, shorter ones are labeled as space allows; hovering a date inside a bear episode adds the episode duration/current day and HS300 max drawdown to the tooltip (plus actual bear days/segments for merged episodes). Five NAV-series toggles (全天候 / 纯进攻 / 纯防守 / 牛攻熊空 / 沪深300; default only 全天候) control which NAV and drawdown curves render, which series the hover card compares, and which rows appear in the compact metric table above the chart (区间累计, 最大回撤, 夏普比率, 卡玛比率, 相对沪深300, 当前状态; one row per checked series, computed client-side from the range's daily series; the table follows the dataZoom window — dragging the slider or wheel-zooming recomputes every metric for the visible range with an amber caption of window dates/trading-day count, and zooming back to full range resets it); the allweather drawdown is yellow and a 清理缓存 button clears IndexedDB and refetches. The hover card also shows both strategy and HS300 cumulative return from the selected range start to that day; its holdings/contribution sections follow the checked NAV curves (allweather directly from overview rows, pure_attack/pure_defense/attack_cash from lazily fetched `/api/records/strategies/{strategy}` rows when checked or active in the segment tab), so allweather defense and pure_attack attack holdings can be compared side by side; its footer shows the hovered day's strategy drawdown (`drawdown`) and HS300 drawdown (`hs300_drawdown`), matching the lower drawdown chart's hovered points. A compact panel lists every display episode. A “区间统计” toggle puts the chart into drag-selection mode (a DOM overlay across all three grids; ECharts zoom drag is blocked while active): dragging start/end dates shows trading days, strategy return, HS300 return and excess computed client-side from the loaded rows with the start-date close as base; exiting or clearing removes the selection and restores click-to-open-day-modal.

Macro/rankings prefer `today_day` / `today_snapshot`; `CaptureIntradaySnapshot` writes ranking/preview snapshots, while `finance/today/view/settled.py` derives the same shape from `ranking_*` / `fact_macro_*` when snapshots are absent. The preview never writes `allweather_*`. Do not mix intraday values into the settled macro/ranking views.

### Frontend

- React 18 + antd 5 + ECharts + TanStack Query, built with Vite. Entry: `src/main.tsx` → `src/app/Root.tsx` → `src/app/App.tsx`; routes/tabs live in `src/app/routes.tsx`.
- Routes: `/` (首页: framework thesis — macro regime, the two strategy sleeves, and the bull/bear execution mapping; the top-left `Pentad` logo links here), `/docs` (文档: left-sidebar articles — macro four-quadrant, the two strategies, attack/defense factors, market lessons 知止/勿空/智勤, and the fourth article on the allweather calculation engine), `/dictionary/today` (top-level Today page), `/records` (top-level allweather history: overview chart, daily modal, rebalance-interval table), `/dictionary/calendar`, `/dictionary/data/:dataset` (dataset is `etfs | etf-categories | macro | rankings | allweather`; legacy `/dictionary/etfs|macro|rankings|allweather` redirects), and `/dictionary/schedule` under the 运维 navigation, `/etf/:code`, `/flows` (份额: exploratory **broad-based-only** primary-market flow page backed by `etf_flow_daily` — daily net-creation bars (Δshares × raw close, split-restored, IPO-day excluded, only `category='broad'` rows stored) + 20-day rolling sum + hover day detail (top in/out broad ETFs) + range stats; read endpoints `/api/flows/{meta|daily|day/{date}|range}` are strictly read-only, refresh is manual via `POST /api/ops/flows/refresh` → `RefreshEtfFlows` TaskRunner task, never scheduled), and `/ops/pipeline`. The header is `今日 | 记录 | 运维 | 份额 | 文档`; 运维 is a click dropdown with calendar, data-library, and schedule entries. The 运维 page has tabs 交易日历 / 数据字典 / 定时任务; the schedule tab exposes the six scheduled jobs with next-run countdowns, actions, target tables, and Python entry points. `/ops/pipeline` remains the observation-only data-link page for scheduler, watermarks, and task history; calendar refresh and rebuild/shares actions live in the calendar and data-library tabs. The Today page auto-switches to a mobile shell (`/m/today|rankings|records|my`, bottom tab bar) under a <768px viewport; `pentad.layout=desktop` locks the desktop version and the desktop header then shows a 移动版 button to return. The Today and Records pages are read-only.
- Code is organized by feature under `src/features/<feature>/`; shared formatting/charts/ranking UI live in `src/shared/`. Use the `@/` path alias.
- ETF classification is documented in `docs/etf-classification.md`: `backend/app/finance/marketdata/etf_categories_static.csv` (`code,category,industry,board`) and `etf_industry_exposures_static.csv` are default seeds only, inserted for codes/exposures missing from the DB and never overwriting edits. Runtime metadata options live in the four DB tables above; the category page (`/dictionary/data/etf-categories`) has four tabs: read/edit list with filters/pagination and row modal (set/edit/remove classification, primary industry, board, multi-industry exposures), exposure list with row edit, rules/config, and manage (metadata CRUD + Agent). There is no classification rule engine, no `source/note/confirmed_at` fields, and no pending/confirmed state. `industry` is valid only for categories with `allow_industry` (currently `industry_theme`); `board` is board affiliation where `allow_board`; only `category='broad'` small-board ETFs participate in the 0.20 linkage penalty; industry/style/other boards are display/filter only; bond/cross_border never carry a board; large broad ETFs have no board. Exposures sum to 1 per `industry_theme` code and include the primary industry as the largest weight. All association/exposure/board-link changes bump `etf_category_revision` and log an `etf_data_change` repair record (`repair_from=2015-01-01`); label/description/sort/allow-flag metadata edits do not. Deletion of an option is refused while referenced.
- ETF classification management & embedded Agent APIs: `POST /api/etfs/categories/associations`, `DELETE /api/etfs/categories/associations/{code}`, `PUT /api/etfs/categories/exposures/{code}`, `POST|PUT|DELETE /api/etfs/categories/options/{kind}[/{value}]`, `PUT /api/etfs/categories/boards/{board}/industries`, `GET /api/etfs/categories/agent/config`, `POST /api/etfs/categories/agent/chat`, `POST /api/etfs/categories/agent/apply`. The Agent is manual-only: the frontend stores provider/API key/model/base URL in browser `localStorage` only (`pentad.etf-category.agent.v1`), sends the key per request, and the backend falls back to `DEEPSEEK_API_KEY` / `PENTAD_AGENT_API_KEY` env vars (never returns/persists/logs the key). Prompt version `etf-classification-agent-v2` is generated dynamically from DB metadata with cache-friendly ordering (stable rules/actions/protocol first, volatile metadata snapshot last; user prompt puts normalized context + capped 160-row scope snapshot with summary before the user question so DeepSeek automatic prefix caching can hit); response includes `usage` (`prompt_tokens`, `completion_tokens`, `total_tokens`, `prompt_cache_hit_tokens`, `prompt_cache_miss_tokens`) shown in the UI. Frontend passes `context {active_tab, filters, visible_codes, selected_codes}`; only `set_classification | set_exposures | set_board_industries` changes are allowed, applied only after manual confirmation via `/agent/apply`, which reuses the same backend validation/write path through `ManageEtfClassification`.
- ETF data quality & repair: `finance/marketdata/changes.py` records historical-change events (price adjustments, full qfq repair, raw daily/share revisions, share-scale classification, category/industry edits) in `etf_data_change`; `finance/marketdata/quality.py` and `scripts/check_etf_data.py` run read-only consistency checks; `application/commands/repair.py` rebuilds macro → rankings → allweather from the earliest affected date and is triggered automatically after settlement/share patches when pending changes or self-check findings exist. `GET /api/ops/quality` returns the report + repair plan; `POST /api/ops/repair` submits the repair task.
- NumPy compute tasks: range rebuilds use three standalone local tasks — `finance/macro/numpy_task.py` (`run_macro_numpy`), `finance/rankings/numpy_tasks/` (`run_rankings_numpy`), and `finance/allweather/numpy_tasks/` (`run_allweather_numpy`, batch-loaded facts + unchanged pure `step_day` + single-transaction `save_results`; it also invokes `run_peer_range_numpy` for pure attack/defense). `MacroService.rebuild`, `RankingService.build_range`, and `pipeline.run_allweather` delegate to them; outputs are regression-tested against the old single-day paths. `scripts/run_numpy_tasks.py --task macro|rankings|allweather|all` runs each task independently without network access.
- Market lesson charts (`src/features/docs/components/MarketLessonChart.tsx`) read the static `src/features/docs/data/marketLessons.json`, generated by `backend/scripts/build_market_lessons.py` from the current DB and engine rules. Pure-attack lines are forced-bull counterfactuals started from an allweather attack checkpoint before each window; the 熊市空仓 (bear-cash) line holds cash during merged red danger-background bear episodes and otherwise follows pure attack (previous-day signal, next-day effect); all three charts draw merged red masks with lane-packed labels in the records-page style (`xx日 · HS300 max drawdown`, from `bear_episodes`). Charts show interval return percentages at line ends and render a comparison table of interval return and max drawdown (`comparison`) for the strategies each window discusses. Tooltips include macro, portfolio state, and per-ETF holdings/contribution. These are teaching snapshots, not runtime queries.
- Attack factor docs (`src/features/docs/articles/AttackFactors.tsx`, `data/attackFactors.ts`, `components/AttackFactorGallery.tsx`) have a read-only real-ETF selector (A-share equity ETF universe) backed by `useEtfs` / `useKline` / `useShares`; price factors use candlesticks, flow uses a shares line, amount uses bars, and MACD uses DIF/DEA plus a histogram. The favorable/unfavorable cases remain deterministic mock paths and are explicitly labeled as simulated. The code rewards shallow `dd60` and strong `z20` — the labels “60日回撤/20日超跌” are legacy and the opposite of a naive mean-reversion reading. The article also documents the two conditional penalties: high-vol/high-position and industry split risk.
- All HTTP goes through `src/api/client.ts` (`getJson` / `postJson`, `BASE_URL`, `cache: no-store`, 20s default / 60s heavy timeout); domain types live in `src/api/types/`.
- Vite dev server is port 5177 and proxies `/api` to 8003 (override with `VITE_API_TARGET`); `VITE_APP_BASE` supports subpath deployment.

## Backend code style SOP（默认执行，无需提醒）

适用于 `backend/` 的结构调整与重构；除非任务明确要求改变规则或外部协议，否则每次改动默认遵守并自检。

### 1. 文件与子包拆分

- 单一模块只承担一类职责；当一个模块同时包含数据结构、输入组装、输出序列化和主流程编排时，拆成子包：
  `models.py`（数据结构）、`facts.py` / `inputs.py`（输入适配）、`payload.py` / `outputs.py`（输出适配）、`runner.py` / `step.py`（主流程）、`__init__.py`（只做导出与兼容）。
- 参考现有实现：`engine/`（纯规则分层）与 `runtime/preview/`（盘中预估子包）。
- 移动或重命名模块时，同步更新所有调用方和测试；需要兼容旧导入时只保留薄 re-export 层，不保留逻辑副本。
- 保持分层依赖方向：`engine/` 纯函数不碰数据库、网络或运行时；runtime/application 负责事实与边界适配；禁止循环依赖。

### 2. 主方法 + 子方法（可读性优先）

- 对外唯一入口应是薄主方法（如 `step_day`、`build_today_preview`），只按执行顺序调用子方法；打开主方法即可读懂完整流程，步骤注释/文档与规则文档一致。
- 每个子方法只负责一个阶段，命名表达意图（如 `_mark_day`、`_load_previous_state`、`_execute_rebalance`），并按执行顺序排列；避免 100 行以上的单函数和把多阶段逻辑塞回主方法。
- 阶段结果用有字段名的私有 frozen dataclass 或明确返回类型表达，不用裸 tuple 或临时 dict 传递复杂上下文。
- 主方法只做编排与串联，业务规则、边界判断和展示加工分别落在对应子方法中。

### 3. 用结构体表达对象，不拿 dict 当对象

- 内部输入、输出、请求、响应、中间状态统一使用 `@dataclass(frozen=True)`（或项目已有等价强类型结构），字段要有明确类型；禁止用 `dict[str, Any]` 在内部传递业务对象。
- `dict` 只允许出现在外部边界：HTTP JSON、SQLite/快照 JSON、第三方 payload、配置对象。边界转换必须集中且显式：
  - 入口：`Model.from_payload(...)` / `from_payloads(...)` 或明确的 adapter 函数；
  - 出口：`Model.to_dict()` 或明确的 serializer，字段名、空值语义和既有 wire contract 必须保持不变。
- 结构体只承载数据与简单派生，不承载 DB/网络 I/O 或隐式全局状态；修改结构时同步更新调用方、测试和边界序列化测试。
- 对外 JSON/API 字段本身不应因内部结构体化而改变；保持 wire 格式稳定，除非用户明确要求变更接口。

### 4. 对外接口与业务聚合方法必须写清楚注释（强制）

- 适用范围：`*/api.py` 中的 Protocol / 对外接口、`runtime/*` 与 `application/*` 的用例入口、对外 service 方法、模块 `__init__` 暴露的公共入口，以及带有强业务语义的聚合方法（如重建、结算、预估、排名、宏观计算）。
- 这类方法不能只靠函数名表达含义；模块、类和方法都必须有清晰的中文 docstring，让读者不看实现也能理解用途。参考 `finance/allweather/api.py`。
- 每个对外/聚合方法至少写清楚：
  1. **业务作用与调用场景**：这个方法解决什么问题、什么时候被谁调用；
  2. **输入语义与关键约束**：参数代表什么，是否有 settled / checkpoint / 区间 / 只读等前置条件；
  3. **输出含义**：返回什么业务结果，强类型结构与空值/blocked 的语义；
  4. **副作用与持久化边界**：是否写官方表、只写 snapshot、是否联网，还是纯只读；
  5. **失败、降级与 blocked 行为**：抛错、返回 `blocked_*`、返回 `None` 还是回退；
  6. **内部落点**：Protocol 方法对应哪个 runtime 子包/流程（如 pytest 之外的实现位置）。
- 纯技术/计算辅助函数的注释可以简洁，聚焦公式、单位、rounding 与边界；但业务聚合方法必须完整说明“业务契约”，不能只写“执行 xx”或重复函数名。
- 修改对外方法的签名、语义、副作用或失败行为时，必须同步更新 docstring；模块级 docstring 说明本模块在分层中的位置和上下游。
- 自检标准：随机打开一个对外接口文件，不看实现也应能回答“谁调用、做什么、写不写库、失败怎么办”。

### 5. 写入路径唯一（single writer，防止时序问题）

- 同一类事实、snapshot 或 official 记录只能有**一个写入入口 / 一个计算生产者**；定时任务、页面接口、查询读模型都必须复用这条路径，禁止各自实现一份计算写入。
- 查询接口严格只读：不写数据库、不触发后台写入，也不在请求路径里做与物化快照并行的兜底重算。缺少物化数据时只能读取既有快照或回退只读 official 数据。
- 盘中 snapshot 只由定时任务触发；盘后 official patch 只由收盘任务基于最终 settled 数据执行；两者不得提供手动写表入口。
- 所有写入任务通过 `TaskRunner` 串行提交，保持幂等；禁止多个任务/线程同时写同一数据或按时间窗口并发触发同一事实。
- 改造或新增功能前先确认写入链路是否已经存在；如果发现第二处写入/计算路径，必须先合并或删除，再提交变更。
- 自检：搜索相关表的所有写入点与计算调用，确认只有一个生产者；读接口里不能出现 `save_*`、写事务或重复的计算兜底。

### 6. 重构完成前必须自检

- 运行 `cd backend && .venv/bin/ruff check . && .venv/bin/python -m pytest -q`。
- 行为保持型重构（引擎、preview、读模型、计算层）必须用同一输入对比改前改后输出字段，或补充针对性测试；除明确需求外不改变策略规则、8 位小数 rounding、`reason` / `data_note`、排序与 JSON 字段语义。
- 检查所有调用方、Protocol、application 用例、测试是否已迁移；保留兼容导出时确认旧路径仍可用。
- 确认只有一条写入/计算路径；读接口未触发写入，也未做与定时物化并行的兜底重算。
- 确认主方法、子方法、数据结构、边界适配四层职责在代码中可直接找到；对外接口和业务聚合方法的 docstring 已写清业务语义、输入输出、副作用与失败行为。
- 同步更新相关中文注释、docstring、docs 与 CLAUDE.md。
- 不要等用户提醒以上规范；默认主动执行，并在完成汇报中简述结构与验证结果。

## UI/UX review rules (同理心 · 自我检阅 · 第一印象 · 前端美学)

Every frontend change is reviewed against these before it is considered done:

- **Empathy first**: name the question the person is asking at that moment ("which ETF caused this return?", "what changed today?"), then make the UI answer it in place. Do not hide the answer behind another click when a compact inline view can show it.
- **Rich, drillable data**: every aggregate must expose the next useful level. A segment needs per-ETF interval return and contribution; a day needs holdings, per-ETF daily return and contribution. Aggregate and detail numbers must reconcile; use `pp` for contribution, `%` for return, and `亿份`/`元` for quantities.
- **First impression**: the page should state one conclusion in five seconds. Use a clear hierarchy (page title → filter row → headline stats → chart → drill-down table), whitespace, and one card rhythm. No raw English reason codes, no dense tooltip log dumps, no cramped controls.
- **Frontend aesthetics**: use the existing theme tokens and spacing rhythm (8/12/16); hairline borders; tabular numbers in tables; A-share red-up/green-down only for returns, blue for weight/quantity changes, amber for defense/risk; muted text for secondary labels. Tooltips and modals should feel designed, not like a debug printout.
- **Filters**: one filter row above the data it scopes. For the records history, presets are followed by a single **start-date** picker; the end is the latest settled day, never a second date input.
- **Self-review**: before reporting done, inspect the page in a real browser at desktop and mobile widths; check hover, click, loading, empty/error, long names, overflow, dark/light contrast, and the chart tooltip. Run lint/build and the relevant backend tests.

## Conventions

- 后端结构化、强类型与主方法/子方法规范默认按上面的 **Backend code style SOP** 执行，无需再次提醒。
- Code comments, docstrings, UI copy, and commit messages are Chinese; keep new text in Chinese.
- Python targets 3.9, so every module uses `from __future__ import annotations`. Ruff: line length 120, rules `E,F,I,UP,B`, first-party `app`.
- Dates are `YYYY-MM-DD` strings; timestamps are `YYYY-MM-DD HH:MM:SS`. "Day" always means trading day.
- The backend runs one at a time through `TaskRunner`; scheduler and Ops manual triggers share it. Read endpoints are strictly read-only.
