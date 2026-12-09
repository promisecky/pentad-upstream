# 后端代码地图（backend/）

这份文档回答一个问题：**`backend/` 下每个目录和文件到底负责什么，改一个需求应该看哪里。**

先记住一条主线，后面所有目录都是围绕它分工的：

```text
外部数据源
  ↓  data/fetch/        只负责“怎么从网上拿”
L1 原始表
  ↓  data/store/        只负责“怎么读写 SQLite”
services/scoring/      纯计算：特征、因子、core8 分数
domain/                纯策略：状态机、执行引擎、日度账本（无 I/O）
  ↓  ops/               编排：回填、刷新链、策略实体、账本、调度
L2 事实表 / L3 策略表
  ↓  pages/*/router.py  HTTP 适配：只读实体，不重算策略
frontend
```

分层规则：

- `data/` 可以碰网络和 SQLite；
- `domain/` 不能 import FastAPI / SQLite，只做纯函数；
- `services/` 做可复用计算和读模型，不写 HTTP 入口；
- `ops/` 做任务编排，可以把 data/services/domain 串起来；
- `pages/` 只做 API 适配，不新增策略逻辑；
- `scripts/` 是一次性/运维 CLI，不参与在线请求。

---

## 根目录

| 文件 | 作用 |
|---|---|
| `main.py` | FastAPI 入口：建 schema、挂载所有 router、启动刷新调度器和盘中采样、预热防御篮子。 |
| `requirements.txt` | Python 依赖。 |
| `ruff.toml` | 代码规范（行宽 120 等）。 |

---

## `data/`：原始数据层（L1）

### `data/config.py`

系统级常量：数据目录、SQLite 路径、腾讯/新浪/中证 URL、超时、限速、缓存时间。

### `data/database.py`

SQLite 连接与**原始层 schema**：`etfs`、`etf_daily`、`etf_shares`、`etf_share_scale`、`trade_calendar`、`indices`、`index_daily`。
还负责兼容旧库的轻量迁移（例如新增 `etf_daily.raw_close`）。

### `data/fetch/`：只负责“从外部拿数据”

| 文件 | 能力 |
|---|---|
| `etf_list.py` | 全量 ETF 清单：东财实时列表优先，天天基金静态清单兜底；维护上市/退市状态。 |
| `calendar.py` | A 股交易日历（akshare/新浪）。 |
| `kline.py` | 腾讯日 K（默认前复权 qfq，`fq=""` 为未复权 raw）；区间按 850 自然日分块，新浪降级，全局 0.2s 限速。 |
| `shares.py` | ETF 每日份额：上交所官网全历史 + 深交所（akshare）。 |
| `index_kline.py` | 中证官方指数日线（CSIndex index-perf），含市盈率/成分数。 |
| `realtime.py` | 腾讯实时行情（盘中现价），供 Today 和盘中预演。 |
| `adjust.py` | 用 raw/qfq 比值台阶判断份额跳变是折算（split）还是真实申赎（flow）。 |

### `data/store/`：只负责“怎么读写 SQLite”

| 文件 | 能力 |
|---|---|
| `database.py` | 连接、WAL、原始表 schema、迁移。 |
| `etf_repo.py` | `etfs` 清单 CRUD、生命周期、覆盖率统计。 |
| `daily_repo.py` | `etf_daily` 日 K 写入/查询；`raw_close` 回填与批量导入；缺口查询。 |
| `shares_repo.py` | `etf_shares` 份额读写；`etf_share_scale` 折算事件读写。 |
| `index_repo.py` | `indices` / `index_daily` 读写。 |
| `calendar_repo.py` | `trade_calendar` 读写。 |
| `analytics_repo.py` | L2 事实表：`fact_macro_daily`、`fact_macro_breadth`、`factor_core_daily`、`factor_defense_daily` 的读写。 |

---

## `domain/`：纯策略层（无 I/O）

| 文件 | 能力 |
|---|---|
| `contracts.py` | 策略共享契约：策略 id、breadth 阈值 0.30、相关性上限 0.80、权益 40%、国债 `511010`、评估起点 `2018-01-01`。 |
| `entities.py` | 领域实体/值对象。 |
| `strategy.py` | 三策略纯状态机：`core` / `gated` / `defense` 的状态转移。 |
| `execution.py` | 日频执行引擎：生成 segments / NAV；周中风险事件会截断当前 segment。 |
| `ledger.py` | 节点决策 → 每日持仓 + 原子成交；买卖都按决策日收盘。 |

> 这一层不 import FastAPI / SQLite，方便单测和回放。

---

## `services/`：可复用计算与读模型

### 入口/基础设施

| 文件 | 能力 |
|---|---|
| `data_clock.py` | 官方 `as_of` 的唯一裁定入口（以日度账本结算日为准）。 |
| `read_model.py` | `api_read_model` 缓存：只存可重建响应；`app_meta.data_revision` 版本控制。 |
| `architecture.py` | `/api/architecture` 的 canonical spec：表、API、页面、链路、表角色/替代关系。 |
| `strategy_store.py` | L3 `strategy_*` 表（排名/状态/持仓/交易/事件/净值/周月汇总）的 CRUD。 |

### `services/scoring/`：评分与特征

| 文件 | 能力 |
|---|---|
| `features.py` | 核心特征构造：收益/波动/回撤/份额流/AUM/成交额、候选过滤（AUM、A 股、相对流动性）。AUM/成交额优先 `raw_close`。 |
| `ranks.py` | 截面秩变换（并列取平均），供因子分和分位共用。 |

#### `services/scoring/core/`

| 文件 | 能力 |
|---|---|
| `score.py` | core8 六因子打分、`amount_z_60`、因子明细。 |
| `rebalance.py` | 5 交易日换仓网格、top 5、buffer 15。 |
| `data.py` | 单节点取数与评分：加载截止 signal_date 的行情/份额/基准，T-1 份额口径。 |
| `store.py` | `fitted_core_summary` / `fitted_core_pick` 持久化。 |
| `decisions.py` | core 决策读侧时间轴：合并节点（以及历史 override）供账本/API 使用。 |

#### `services/scoring/descriptors/`

| 文件 | 能力 |
|---|---|
| `slices.py` | 时点切片：把截至 signal_date 的行情/份额窗口切给特征层。 |
| `scale.py` | 份额口径归一：折算/拆分换算到最新口径，同时保留 `shares_raw`。 |
| `profile.py` | 成交画像：成交额、换手率、量比、缩量回撤（成交额用 `raw_close`）。 |
| `factors.py` | 趋势/风险因子：52 周位置、均线结构、风险调整动量、回撤、胜率、beta。 |
| `cross_section.py` | 截面位置与基准对比：多因子分位、主题相对强度、相对沪深300 超额/敏感度。 |
| `themes.py` | ETF 名称 → 主题归一，用于相对强度和归因聚合。 |

#### `services/scoring/reason/`

| 文件 | 能力 |
|---|---|
| `ranking.py` | 通用入选理由：因子 JSON + 综合分文案。 |
| `core8.py` | core8 专属入选理由。 |

### `services/kline/`

| 文件 | 能力 |
|---|---|
| `aggregate.py` | 日 K → 周 K / 月 K（ISO 周、自然月，标签取组内最后交易日）。 |
| `macd.py` | MACD(12,26,9) 与周期状态（水上/水下、走强/走弱）。 |
| `states.py` | 信号日的日/周/月 MACD 状态、趋势分；`MacdStateProvider` 按需加载。 |

### 宏观

| 文件 | 能力 |
|---|---|
| `macro_snapshot.py` | 日度广度/MA60 水位快照：`fact_macro_breadth` 物化；权益 ETF 的水上/水下、主题聚合、成交额/规模。 |
| `macro_intraday.py` | 今日实时广度：用物化 `ma59` 阈值 + 全市场现价，约 15 秒采样（不落事实）。 |

---

## `ops/`：后台编排层

| 文件 | 能力 |
|---|---|
| `bootstrap.py` | 空库“一键准备”：按依赖顺序跑通数据层到策略层。 |
| `jobs.py` | 单项回填：ETF 清单、交易日历、日 K、份额、指数、折算甄别；日 K 会同步补 `raw_close`。 |
| `analytics_backfill.py` | L2 宏观事实 `fact_macro_daily`（以及 legacy core 因子）重建；支持窗口增量。 |
| `core_backfill.py` | core8 节点回填：从最早缺失节点开始，top5/buffer15，规则版本 `core8-t1-v8`。 |
| `defense_live.py` | **canonical live 防御状态机**：风险日触发、锁定到下一节点、节点换篮子/恢复、写防御持仓/交易/事件/NAV。 |
| `defense_plan.py` | **遗留**：旧防御纯决策链（v6 core 排除时代），当前生产无引用，可删除候选。 |
| `strategy_sync.py` | 把 legacy 节点/归因数据投影成 L3 `strategy_*` 读模型；防御由 `defense_live` 写入。 |
| `strategy_ledger.py` | 节点决策 → 三策略日度账本：`strategy_state_daily` / `position_daily` / `trade_ledger`。 |
| `ledger_nav.py` | 从日度账本持仓派生官方 NAV（三策略统一口径）。 |
| `strategy_backfill.py` | 历史迁移 CLI：把旧曲线/节点导入 L3；正常刷新链不走它。 |
| `refresh_chain.py` | 收盘/凌晨刷新链的步骤编排：行情/指数/份额 → 宏观 → core 节点 → 策略 → 账本。窗口增量在这里计算。 |
| `scheduler.py` | 定时任务：00:20 份额链、18:30 收盘链、22:30 late chain，失败重试/冷却；链在子进程跑。 |
| `background.py` | `/jobs` 页面用的后台任务执行器（线程、进度、单实例）。 |
| `seed.py` | `backend/seed/*.csv.gz` 冷启动快照的装载/导出。 |

---

## `pages/`：HTTP 适配层

### `pages/strategy/router.py`

**canonical 策略 API**：`/api/strategies/*`，包括：

- `/overview`：三策略今天的状态、动作、持仓；
- `/compare`：三策略 + HS300；
- `/ledger`：周/月汇总；
- `/{id}/ledger`：单策略日度账本 + 决策段；
- `/{id}/nodes`：节点视图（legacy 详情）。

页面只读这里，不在前端算策略。

### `pages/macro/router.py`

宏观总览：HS300 K 线/MA250、breadth60 历史、四象限、MA60 水位热力图；`/live` 是今日实时估算。

### `pages/daily/`

| 文件 | 能力 |
|---|---|
| `router.py` | legacy `/api/dailypick/*`：每日入选、次日收益、筛选漏斗、盘中预演。 |
| `nodes.py` | 节点视角：收益、买卖动作、持有区间。 |
| `live/context.py` | 盘中预演取数：现价合成今日 bar、历史上下文、节点持仓。 |
| `live/rows.py` | 盘中全量排名行（与收盘 screen 同构）。 |
| `live/preview.py` | 盘中 core8 预演（不落库）。 |
| `screen/rank.py` | 单日筛选漏斗与全量排名。 |
| `screen/store.py` | 单日筛选快照落盘。 |
| `screen/cache.py` | 筛选快照读取缓存。 |
| `review/store.py` | 日度记录持久化（`fitted_daily_*`）。 |
| `review/build.py` | 日频复盘主流程：节点持仓 → 次日结算 → 落库。 |
| `review/evaluate.py` | 事后评估：只读下一交易日收益。 |
| `review/attribution.py` | 旧归因曲线（历史审计/门控回退仍用）。 |
| `review/execution.py` | **遗留**：旧“周四收盘卖/周五开盘买”工具；现仅 `nodes.py` 复用它取价格。 |
| `review/defense.py` | **canonical 防御篮子选择器**：硬门槛、MA60 水下剔除、相关性去重、40/60 逆波动权重、流动性门槛；预览和 live 共用。 |

### `pages/etf/router.py`

标的清单、日/周/月 K 线、MACD 状态、份额区间、实时报价。

### `pages/jobs/`

| 文件 | 能力 |
|---|---|
| `router.py` | `/api/data/*`：触发回填、一键准备、任务状态、定时任务视图。 |
| `readiness.py` | 数据就绪度：缺口、异常值、份额/指数覆盖（`/api/dataset`）。 |

### `pages/architecture/router.py`

`/api/architecture`：表/API/页面/链路血缘，只读。

---

## `scripts/`：CLI 与运维

| 文件 | 能力 |
|---|---|
| `analytics_backfill.py` | L2 宏观/因子回填。 |
| `strategy_backfill.py` | L3 策略迁移回填。 |
| `build_seed.py` | 从本地库导出 `backend/seed` 冷启动快照。 |
| `prod_shadow.py` | 生产快照 → 本地全量重算 → 导出派生表 → 生产事务导入。生产禁止全量计算。 |
| `backfill_raw_close.py` | 回填 `etf_daily.raw_close`，支持多轮补齐缺口。 |
| `import_raw_close.py` | `raw_close` 的 export/import（生产只补新列，不覆盖其它行情）。 |

---

## `tests/`

按关注点分：

- 数据/抓取：`test_kline.py`、`test_kline_states.py`、`test_etf_list.py`、`test_realtime.py`、`test_index_kline.py`、`test_macd.py`；
- 存储/调度：`test_store.py`、`test_jobs.py`、`test_scheduler*`、`test_bootstrap.py`、`test_seed.py`；
- 评分：`test_daily_core.py`、`test_daily_core_backfill.py`、`test_ranks.py`、`test_raw_close.py`；
- 策略/账本：`test_strategy_state_machine.py`、`test_execution_engine.py`、`test_ledger_domain.py`、`test_strategy_ledger.py`、`test_strategy_sync.py`；
- 防御：`test_defense_selection.py`、`test_defense_live.py`、`test_core_defense_independence.py`；
- API/页面：`test_strategy_api.py`、`test_daily_*.py`、`test_macro_*.py`、`test_etf_router.py`、`test_architecture.py`、`test_read_model.py`。

`conftest.py` 把 `DAILYSCOPE_HOME` 指向临时目录，并在每个测试前清空所有表，所以测试不碰真实数据、不需要网络。

---

## 常见问题应该看哪里

| 问题 | 入口 |
|---|---|
| 今天为什么买这 5 只？ | `pages/strategy/router.py` → `ops/strategy_ledger.py` → `fitted_core_pick` → `services/scoring/core/data.py` → `features.py` + `score.py` |
| 为什么防御触发/持有这些？ | `ops/defense_live.py`（状态机）→ `pages/daily/review/defense.py`（篮子）→ `fact_macro_daily.risk_condition` |
| 每天的行情/份额怎么进库？ | `ops/refresh_chain.py` → `ops/jobs.py` → `data/fetch/*` → `data/store/*` |
| 回测/净值怎么算？ | `domain/ledger.py` → `ops/strategy_ledger.py` → `ops/ledger_nav.py` |
| API 为什么快/缓存在哪？ | `services/read_model.py` + `api_read_model` 表 |
| 某个字段/表是谁产的？ | `services/architecture.py`，或打开 `/architecture` 页面 |
| 新增一个页面 API 应该放哪？ | `pages/<domain>/router.py`，只读 `services/strategy_store` / 事实表，不重算策略 |

---

## 最容易让人觉得“乱”的遗留文件

| 文件 | 状态 |
|---|---|
| `ops/defense_plan.py` | v6 core 排除时代的纯决策链，当前无生产引用；可删除。 |
| `pages/daily/review/execution.py` | 旧混合执行工具；正式执行已是“决策日收盘同时买卖”。仅 `nodes.py` 复用取价函数。 |
| `pages/daily/review/attribution.py` | 旧归因 NAV；仍作为 gated 门控回退/迁移参考，不再是官方净值来源。 |
| `fitted_daily_*` / `review/build.py` | legacy 日度记录层；`/api/dailypick/*` 和旧页面仍用，但不是策略真源。 |
| `fitted_core_override*` | v7 起不再写；表保留用于历史审计。 |
| `ops/strategy_backfill.py` | 历史迁移 CLI，正常刷新链不调用。 |

判断“新逻辑该放哪”时，以 `strategy_*` / `fact_*` 为真源：

- 新策略计算 → `services/scoring/` 或 `domain/`；
- 新回填/刷新 → `ops/`；
- 新查询 → `pages/*/router.py` + `services/strategy_store`；
- 不要往 `fitted_*` 或前端加策略逻辑。

---

## 数据层的四类角色

`services/architecture.py` 给每张表标了 `role`：

| role | 含义 | 例子 |
|---|---|---|
| `raw` | 外部原始数据 | `etf_daily`、`etf_shares` |
| `fact` | 计算出的时点事实 | `fact_macro_daily`、`factor_defense_daily` |
| `read_model` | 可丢弃、可重建的读模型/缓存 | `strategy_*`、`api_read_model` |
| `legacy` | 历史层，等替代 | `fitted_core_*`、`fitted_daily_*` |

只有 `read_model` 可以安全清空重建；`raw` / `fact` 永远不要当缓存删。
