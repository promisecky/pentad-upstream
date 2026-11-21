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
  ├─ strategy_state_daily  三策略每日状态（normal/cash/defense）
  ├─ strategy_holding_daily三策略每日目标持仓/权重
  ├─ strategy_trade        三策略交易记录（信号/执行/价格/原因）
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
- L3 表：`strategy_ranking`、`strategy_state`、`strategy_holding`、`strategy_trade`、`strategy_nav`
- 迁移回填：
  - `backend/scripts/analytics_backfill.py`
  - `backend/scripts/strategy_backfill.py`
- 统一 API：`/api/strategies/*`
- 前端已删除 `frontend/src/data/defenseCurve40.json`、`strategyHoldings.json`
- 历史防御曲线、三策略持仓、节点表、tooltip 改读 `/api/strategies/*`

### 兼容

- 旧 `fitted_*` 与 `/api/dailypick/*` 保留，避免一次性切断页面；
- 新表先写/先读，旧表逐步只做历史兼容；
- 2015-2017 仅展示，不作为正式评估结论。
