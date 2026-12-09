# 后端代码地图（backend/）

这份文档回答一个问题：**每个目录/文件负责什么，改一个需求应该看哪里。**

主线：

```text
外部数据源
  ↓  domains/marketdata/sources/     网络抓取
L1 原始表
  ↓  domains/marketdata/repositories/ SQL 读写
domains/scoring/                   特征、评分、因子
domains/strategy/                  纯策略、执行引擎、日度账本、防御篮子
  ↓  pipelines/                     回填、刷新链、策略实体、账本、调度
L2 事实表 / L3 策略表
  ↓  pages/<页面>/                  HTTP 只读实体
frontend
```

分层规则：

- `domains/` 可碰 SQLite/网络，但不 import `pages/`、`pipelines/`、`legacy/`；
- `pages/` 只做 API 适配和读取编排，不写事实表；
- `pipelines/` 是后台数据生产，不服务 HTTP；
- `legacy/` 是历史层，不再新增；
- `scripts/` 只做薄 CLI。

---

## 一级目录

| 目录 | 职责 |
|---|---|
| `pages/` | 一级 = 前端页面；页面内按功能拆（today/trades/backtest/overview/live...） |
| `domains/` | 跨页面共享的领域内核：行情、评分、策略、宏观、共享基础设施 |
| `pipelines/` | 后台写数据：刷新链、回填、策略同步、日度账本、启动/迁移 |
| `legacy/` | 旧日度记录、旧归因/执行、旧 `/api/dailypick` 明细、历史迁移 |
| `scripts/` | CLI：`prod_shadow`、`backfill_raw_close`、`import_raw_close`、seed |
| `tests/` | 路由契约、领域边界、各层回归 |
| `seed/` | 冷启动 CSV 快照（数据，不是代码） |

---

## pages/：页面层

| 前端页面 | 后端目录 | 页面内功能 |
|---|---|---|
| `/strategy/today` | `pages/strategy/today/` | overview、live、screen、defense、dailypick |
| `/strategy/trades` | `pages/strategy/trades/` | ledger、nodes、events、trades |
| `/strategy/backtest` | `pages/strategy/backtest/` | compare |
| `/macro` | `pages/macro/` | overview、live |
| `/etfs`、`/etf/:code` | `pages/etfs/` | catalog、detail、kline、shares |
| `/jobs`、`/schedules` | `pages/jobs/` | tasks、schedules、readiness、run history |
| `/architecture` | `pages/architecture/` | spec、read-model clear |
| `/factors` | 无独立目录 | 复用 `pages/strategy/today/dailypick.py` 的防御篮子 |
| `/`、`/lessons` | 无后端 | 纯前端 |

### pages/strategy/today

| 文件 | 功能 |
|---|---|
| `router.py` | `/api/strategies/overview`、definitions、macro/latest |
| `dailypick.py` | `/api/dailypick` 只读：days、screen、live、defense、core |
| `live/context.py` | 盘中现价合成今日 bar、历史上下文、节点持仓 |
| `live/preview.py` | 盘中进攻策略预演（不落库） |
| `live/rows.py` | 盘中全量排名行 |
| `screen/rank.py` | 收盘筛选漏斗与全量排名 |
| `screen/store.py` | 单日筛选快照落盘 |
| `screen/cache.py` | 筛选快照读取缓存 |

### pages/strategy/trades

`router.py` 提供周/月台账、单策略日账本、节点、事件、交易、净值、排名。
读 `strategy_state_daily` / `position_daily` / `trade_ledger` / `strategy_nav` / `strategy_event`。

> 例外：复用 `pipelines.build.ledger` 的只读聚合（summary/daily/segments）。

### pages/strategy/backtest

`router.py` 提供 `/api/strategies/compare` 与 `/compare/meta`：三策略 + 沪深300 同轴 NAV、回撤、宏观背景、每日持仓。

### 其他页面

- `pages/macro/router.py`：`/api/macro/overview`、`/live`、`/live/summary`。
- `pages/etfs/router.py`：清单、报价、日/周/月 K、MACD、份额。
- `pages/jobs/router.py`：`/api/data/*`；`dailypick_admin.py`：旧 `/api/dailypick/rebuild|status|nodes|timeline` 写入口；`readiness.py`：`/api/dataset/*`。
- `pages/architecture/router.py` + `spec.py`：表/API/页面/链路 spec。

每个页面目录有 `README.md`，说明端点、功能、读写和共享依赖。

---

## domains/：领域内核

| 目录 | 内容 |
|---|---|
| `contracts.py` | 策略 id、breadth 0.30、相关性 0.80、权益 40%、国债 `511010`、评估起点、`BASELINE_TOP` |
| `entities.py` | 领域实体/值对象 |
| `marketdata/sources/` | ETF 清单、日历、腾讯 K 线、份额、指数、实时、折算甄别 |
| `marketdata/repositories/` | `etfs` / `etf_daily` / `etf_shares` / `indices` / `trade_calendar` 的 SQL |
| `marketdata/kline/` | 周/月聚合、MACD、三周期状态 |
| `scoring/features.py` | 截面特征、AUM/成交额（raw_close）、候选过滤 |
| `scoring/core/` | 进攻策略六因子、5 日换仓网格、T-1 份额取数、节点 store |
| `scoring/descriptors/` | profile、factors、cross_section、scale、slices、themes |
| `scoring/reasons/` | 入选理由文案 |
| `strategy/state_machine.py` | 三策略纯状态机 |
| `strategy/execution.py` | 日频执行引擎（segment/NAV） |
| `strategy/ledger.py` | 节点决策 → 每日持仓 + 原子成交 |
| `strategy/defense.py` | canonical 防御篮子选择器（预览与 live 共用） |
| `strategy/store.py` | `strategy_*` 表唯一读写入口 |
| `facts/store.py` | L2 事实表：`fact_macro_*`、`factor_core_daily`、`factor_defense_daily` |
| `macro/snapshot.py` | 日度广度/MA60 水位快照、权益池 |
| `macro/intraday.py` | 今日实时广度采样 |
| `shared/db.py` | SQLite 连接、schema、迁移 |
| `shared/cache.py` | `api_read_model` 缓存 |
| `shared/clock.py` | 官方 `as_of` 裁定 |
| `shared/background.py` | 后台任务执行器（线程/进度/单实例） |
| `shared/config.py` | 路径、URL、超时、限速 |

---

## pipelines/：后台数据生产

| 目录/文件 | 内容 |
|---|---|
| `refresh/chain.py` | 收盘/凌晨/late 链步骤；窗口增量 `since` |
| `refresh/scheduler.py` | 00:20 / 18:30 / 22:30 槽位、重试、子进程 |
| `fetch/jobs.py` | ETF 清单、日历、日K、份额、指数、折算甄别；日K同步补 raw_close |
| `build/core_nodes.py` | 进攻策略节点回填，规则 v8（持久化标识 `core8-t1-v8`） |
| `build/defense_live.py` | 防御 live 状态机（触发/锁定/恢复） |
| `build/strategy_sync.py` | L3 `strategy_*` 读模型投影 |
| `build/ledger.py` | 日度账本 `strategy_state_daily` / `position_daily` / `trade_ledger` |
| `build/nav.py` | 从账本持仓派生官方 NAV |
| `build/macro_facts.py` | `fact_macro_daily` 重建（窗口增量） |
| `build/daily_records.py` | legacy `fitted_daily_*` 日度记录生产者 |
| `startup/bootstrap.py` | 空库一键准备 |
| `startup/seed.py` | 冷启动快照装载/导出 |
| `transfer/` | 生产 shadow 迁移（脚本入口在 `scripts/prod_shadow.py`） |

---

## legacy/：历史层

| 目录 | 内容 |
|---|---|
| `daily_review/store.py` | `fitted_daily_*` 持久化 |
| `daily_review/attribution.py` | 旧归因曲线（gated 回退/迁移参考） |
| `daily_review/execution.py` | 旧执行工具（价格/日历辅助） |
| `daily_review/evaluate.py` | 旧日度评估 |
| `dailypick/nodes.py` | 旧 `/api/dailypick/nodes|timeline` |
| `migration/strategy_backfill.py` | L3 历史迁移 CLI |
| `migration/defense_plan.py` | v6 旧防御纯决策链（无生产引用） |

---

## 常见问题看哪里

| 问题 | 入口 |
|---|---|
| 今天为什么买这 5 只？ | `pages/strategy/today/router.py` → `strategy_*` → `fitted_core_pick` → `domains/scoring/core/data.py` → `features.py` + `score.py` |
| 为什么防御触发/持有这些？ | `pipelines/build/defense_live.py` + `domains/strategy/defense.py` + `fact_macro_daily.risk_condition` |
| 行情/份额怎么进库？ | `pipelines/refresh/chain.py` → `pipelines/fetch/jobs.py` → `domains/marketdata/sources` → `repositories` |
| 回测/净值怎么算？ | `domains/strategy/ledger.py` → `pipelines/build/ledger.py` → `pipelines/build/nav.py` |
| API 缓存在哪？ | `domains/shared/cache.py` + `api_read_model` |
| 某张表谁产的？ | `pages/architecture/spec.py` 或 `/architecture` |
| 新增页面 API 放哪？ | `pages/<页面>/...`，只读 `domains/strategy/store.py` / 事实表 |

---

## 表角色

| role | 含义 | 例子 |
|---|---|---|
| `raw` | 外部原始数据 | `etf_daily`、`etf_shares` |
| `fact` | 计算出的时点事实 | `fact_macro_daily`、`factor_defense_daily` |
| `read_model` | 可丢弃、可重建 | `strategy_*`、`api_read_model` |
| `legacy` | 历史层，等替代 | `fitted_core_*`、`fitted_daily_*` |

只有 `read_model` 可以安全清空重建；`raw` / `fact` 永远不要当缓存删。
