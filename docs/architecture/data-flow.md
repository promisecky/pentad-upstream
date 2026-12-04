# Pentad 后端实体与数据流（草案）

> 分支：`refactor/backend-entities`
> 目标：把历史回测代码里的隐式数据流，收敛为“原始层 → 日度计算 → 因子/排名 → 策略/交易 → 展示”的可替换分层。
> 本文件先定边界，不立即迁移已有表；迁移按阶段进行，旧 API 保持可用。

## 1. 分层

```text
外部数据源
  │  交易所 / 中证 / 基金公司
  ▼
L1 原始层（append/upsert，不计算信号）
  ├─ dim_etf               ETF 名录
  ├─ fact_etf_daily        日K
  ├─ fact_etf_shares       份额
  ├─ fact_etf_share_scale  折算/申赎甄别
  ├─ dim_index             指数名录
  ├─ fact_index_daily      指数日线
  ├─ dim_trade_calendar    交易日历
  ▼
L2 日度计算层（按 signal_date 幂等重算）
  ├─ fact_macro_daily      沪深300/MA250、breadth60、风险条件
  ├─ factor_core_daily     六因子原始值与分数
  ├─ factor_defense_daily  防御因子原始值、硬底线、防御分
  ▼
L3 排名/策略层
  ├─ ranking_core_daily    每日原始策略排名
  ├─ ranking_core_weekly   节点排名（每 5 日）
  ├─ ranking_defense_daily 每日防御排名
  ├─ ranking_defense_weekly节点防御排名
  ├─ strategy_state        节点决策状态（normal/cash/defense）
  ├─ strategy_holding      节点目标持仓/权重（决策层）
  ├─ strategy_trade        节点动作记录（含 hold，兼容层）
  ├─ strategy_state_daily  三策略每日有效状态（日度账本）
  ├─ strategy_position_daily 三策略每日实际持仓/权重（日度账本）
  ├─ strategy_trade_ledger 三策略原子成交（只含 buy/sell）
  ├─ strategy_nav_daily    三策略每日净值/回撤/统计
  ▼
L4 API/页面
  ├─ 今日：当前宏观状态 + 三策略持仓
  ├─ 节点：节点排名 + 三策略交易计划
  ├─ 历史：三策略净值 + 持仓/交易明细
  └─ 数据任务：抓取/计算/归档运行记录
```

## 2. 关键时间语义

- `signal_date`：用于计算信号的交易日收盘。
- `trade_date`：实际成交日；收盘确认的信号，默认下一个交易日开盘执行。
- `effective_date`：持仓开始生效的交易日。
- 节点（node）：每 5 个交易日一个信号日；节点之间持仓延续。
- 防御事件：任意交易日收盘可触发；触发后锁到下一个节点，节点再判断恢复。

所有计算表以 `signal_date` 幂等覆盖；交易表以 `(strategy, trade_date, code, action)` 唯一。

### 2.1 节点决策 vs 日度账本

```text
节点决策（strategy_state / strategy_holding / strategy_trade）
  = 策略在决策日“想做什么”；保留 hold 动作，供节点页/K 线解释。

日度账本（strategy_state_daily / strategy_position_daily / strategy_trade_ledger）
  = 账户在每天收盘后“实际持有什么”，以及每一笔原子买卖。
```

- 决策日收盘：同时完成减仓/清仓和加仓/买入，避免“开盘买、收盘卖”的日内往返，也不能在 T 日买入后 T 日卖出。
- `strategy_position_daily[date]` 是决策日收盘再平衡完成后的余额；现金日无持仓行。
- 开盘后/收盘前持仓是再平衡前的旧持仓，用于解释当天收益；两者在决策日会不同。
- `strategy_state_daily[date]` 的状态从生效日开始；周中防御触发在触发日收盘截断旧段，次一交易日进入防御。
- 周度/月度汇总只从日度账本的持仓与原子成交聚合，不新增第二套周度交易事实；周/月收益按日度持仓逐日复利，与持仓贡献同源。官方 `strategy_nav` 仍是 Backtest/Compare 的 legacy 回测曲线，周/月账本收益不再读它。
- 段起点 = 决策生效日；段终点 = 下一决策生效日前一交易日。防御触发/恢复会截断段。
- 等权槽位从 5 只变成 4 只时，留下标的的权重会变化，账本会产生对应的原子加仓/减仓成交；
  这是账户权重再平衡，不是新的策略规则。

## 3. 三策略统一契约

```text
strategy_id:
  core       原始策略：节点 top5
  gated      年线限制：沪深300 > MA250 才执行 core，否则现金
  defense    策略+防御：常态 core；风险事件切动态防御，锁到节点
```

共同字段：

```text
strategy_id, signal_date, state, target_weights, entry_date, reason
```

策略差异只允许出现在 **状态机/目标权重**，不允许每个页面各自重算一套。

## 4. 当前代码到新实体的映射

| 现有表/模块 | 新实体 | 迁移策略 |
|---|---|---|
| `etfs` / `etf_daily` / `etf_shares` | L1 原始层 | 原表保留，增加 repository 边界 |
| `index_daily` | `fact_index_daily` | 原表保留 |
| `fitted_daily_summary` | `fact_macro_daily` + `factor_core_daily` | 逐步拆分，先写新表双读 |
| `fitted_core_summary/pick` | `ranking_core_weekly` + `strategy_trade(core)` | 保留旧表，构建适配器 |
| `fitted_daily_pick` | `ranking_core_daily` / `ranking_defense_daily` | 旧表只读兼容 |
| `defense.py` 动态计算 | `fact_macro_daily` + `factor_defense_daily` | 抽出纯函数，不再页面内取数 |
| 前端静态 `defenseCurve40.json` / `strategyHoldings.json` | `strategy_nav_daily` / `strategy_holding_daily` | 第三阶段替换 |

## 5. 运行链

```text
00:20 份额链
  拉取 T+1 份额 → 原始层
  补算前一晚节点 → 因子/排名/交易
  重算最近日度记录

16:15 收盘终值
  日K终值覆盖盘中快照

18:30 收盘链
  日K/指数增量 → 原始层
  份额补缺 → 原始层
  节点重算 → 排名/交易
  日度记录/宏观/净值
  刷新前端缓存

22:30 补链
  中证指数晚发布时补算
```

宏观总览 `/macro` 读取 `/api/macro/overview`：沪深300 K线/MA250 来自 `index_daily` +
`fact_macro_daily`，MA60 水位清单复用 `fact_macro_daily` 的权益 ETF 口径，支持水上/水下/全部
切换（红色=水上、绿色=水下）。四象限图直接用同一份 history：左轴是 MA250 偏离（0 中轴），
右轴是 breadth60 实际值（30% 中轴，30% 标签在右侧）；不新增后端事实表；三张图只做前端
dataZoom/准星联动。只读展示，不含持仓/交易。

定时任务页 `/schedules` 读取 `/api/data/schedules`：任务定义/执行步骤/影响表来自
`ops/scheduler.SCHEDULE_SPECS`，`next_run` 由 `scheduler.next_run_for` 按交易日历计算；
每 5 个交易日节点是策略节奏，由收盘链/份额链检测，不是独立定时器。

刷新链由 `ops/scheduler._chain_subprocess` 在 `spawn` 子进程中执行，阶段与结果通过队列
回传；API 进程不参与 pandas 计算与账本重建，避免共用 GIL 导致接口变慢。子进程 60 秒内
未完成导入并报到时，调度器回退到进程内执行。

页面 `/architecture`（运维 → 数据架构）读取 `/api/architecture`，展示「页面 → API → 表 →
定时器/外部来源」的交互式血缘。canonical spec 在 `backend/services/architecture.py`；
`backend/tests/test_architecture.py` 会校验 SQLite 实际表、页面路由、API 引用和链路读写表
是否全部覆盖。新增表/API/页面/链步骤时必须同步更新该 spec。

## 6. 迁移原则

1. **新表先写、旧表双读**：不直接删旧字段。
2. **纯函数优先**：宏观、因子、状态机、排名、权重都应是可单测的纯函数。
3. **repository 不写业务规则**：SQL 只做读写；策略规则集中在 domain。
4. **页面只读展示实体**：前端不再从静态 JSON 拼策略。
5. **每个阶段可回滚**：新增表/API 与旧路径并行，验收后再删旧路径。

## 7. 当前落地状态（refactor/backend-entities）

### 已完成

- 领域实体：`domain/entities.py`、`domain/contracts.py`、`domain/strategy.py`
- L2 表：`fact_macro_daily`、`factor_core_daily`、`factor_defense_daily`
- L3 表：`strategy_ranking`、`strategy_state`、`strategy_holding`、`strategy_trade`、`strategy_event`、`strategy_nav`
- 日度账本：`strategy_state_daily`、`strategy_position_daily`、`strategy_trade_ledger`；
  `domain/ledger.py` 负责“决策 → 每日持仓 + 原子成交”的纯函数，`ops/strategy_ledger.py` 负责从 L3 节点/事件重建。
- 迁移回填：
  - `backend/scripts/analytics_backfill.py`
  - `backend/scripts/strategy_backfill.py`
- L3 同步：`ops/strategy_sync.py` 从最新 `fitted_core_*` / attribution 重建 core/gated 的状态、持仓、交易、事件、净值；
  年线现金节点也会落库。`refresh_chain` 每轮在日度记录之后调用 `rebuild_macro` + `sync_all`，最后重建日度账本。
- 统一 API：`/api/strategies/*`，新增 `/overview`（三策略今日 + 下一动作）、`/compare`（三策略 + 沪深300）、
  `/ledger`（周/月聚合）、`/{id}/ledger`（单策略日度账本 + 段）。
  `compare` 读取日度账本，周中防御触发会反映到每日 state/持仓；`nav_day_return` 仍是官方净值口径。
- 前端：
  - `/strategy/today`：宏观条 + 三策略状态卡（当前选中 ETF + 动作 + 下一节点预览）+ 全量可搜索/分页排名
    + 三策略持仓对照 + 详情抽屉；原始/防御排名都可展开因子拆解；
  - `/strategy/trades`：默认「账本汇总」按周/月对比三策略；可切「执行明细」看节点/K 线；
    单策略账本可展开每日持仓与逐笔原子成交；
  - `/strategy/backtest`：三策略 + 沪深300 净值/回撤/事件 + 对比表；
  - 旧 `/strategy/live`、`/daily?tab=...` 重定向到新路由。
- 已删除前端静态 `defenseCurve40.json`、`strategyHoldings.json`；策略页只读 `/api/strategies/*`。

### 兼容

- 旧 `fitted_*` 与 `/api/dailypick/*` 保留，避免一次性切断页面；
- 新表先写/先读，旧表逐步只做历史兼容；
- 2015-2017 仅展示，不作为正式评估结论。

### 已知限制

- defense 已由 `ops/defense_live.py` 按 `fact_macro_daily.risk_condition` 日度重建：
  周中触发锁到下一节点；触发日/节点篮子都按 ≤ 决策日的数据由 `defense.build_at(as_of)` 计算，
  MA60 水下候选在选 top3 时跳过；defense `normal` 段仍按定义沿用 core 的持仓/交易。
  防御 `strategy_nav` 由 live 日度持仓复利，不再使用迁移曲线。2015–2017 仅展示，不作为正式评估结论。
- 年线限制（gated）的节点/每日状态仍按 5 日节点决策，日度账本把节点状态从次一交易日生效；
  gated 官方日净值按每日 MA250 gate 复利，两者在节点之间发生 MA250 翻转时可能不同步。
  若要改成每日 gate 决策，需单独回测并明确这是策略规则变更，不能静默切换。
- 日度账本的成交已改为“决策日收盘同时卖出和买入”；core/gated 的官方 `strategy_nav` 仍是历史回测口径
  （买入沿用次日开盘），因此“按成交价重算的组合收益”和“官方日净值”在换仓日可能有差异；
  defense 的官方 `strategy_nav` 已改为 live 日度持仓复利。页面把成交口径和净值口径分开标注，不相互覆盖。
