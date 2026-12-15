# 全天候策略引擎规则（Allweather Rules）

> 状态：设计规则稿。当前仓库已按此实现 `application/` 用例与 `scheduler/` 薄调度；本文描述引擎应遵守的规则和三种运行模式。
>
> 核心结论：**全天候不是数据抓取器，也不是排名计算器，而是消费“宏观 + 两条排名 + 行情”的日度状态机。重建、盘中预估、收盘确认共用同一套 `step_day` 算法，区别只在输入来源、状态来源和落库方式。**

---

## 1. 输入与输出

### 输入

| 输入 | 内容 | 说明 |
|---|---|---|
| `prev_state` | 上一官方交易日的组合状态 | 状态、持仓、现金、NAV、上次调仓日、segment 起始 |
| `macro` | `risk_condition`、`breadth60`、`hs300_below_ma250`、`up_ratio_ma10` | 只读宏观事实；`up_ratio_ma10` 为 `fact_macro_daily.ret1_up_ratio` 的 10 日均值；缺失时引擎保持原状态 |
| `attack ranking` | 进攻排名 `ranks` / `status` | 进攻目标来源 |
| `defense ranking` | 防御候选 `selected` / `vol` / `status` | 防御目标来源 |
| `quotes` | 每只 ETF 的收盘价、价格日期、是否 stale | 盯市与调仓价格 |
| `calendar` | 交易日序列 | 判断当天是否为固定五日节点 |
| `names` | 代码 → 名称 | 展示与交易记录 |
| `qfq_revision` | 前复权基准版本 | 保证输入口径一致 |
| `overlay_vol20` | 沪深300 20 日已实现年化波动率 | 取自 `index_daily`（`fact_macro_daily.hs300_close` 补缺），严格截至当日收盘；供进攻暴露 overlay 使用 |

### 输出

`DayResult` 是引擎的唯一输出，包含：

- `state_before` / `state`：调仓前后状态（`attack` / `defense` / `cash`）
- `regime`：`bull` / `bear` / `null`
- `is_rebalance` / `reason`：是否调仓、原因
- `nav_start` / `nav` / `day_return` / `contribution_sum`
- `positions` / `pnl` / `trades`
- `data_status` / `data_note` / `skipped`
- `overlay_exposure_start` / `overlay_exposure` / `overlay_vol20`：盘前适用的进攻暴露系数、收盘后（次日）的进攻暴露系数与信号波动率
- `state_after`：给下一交易日用的状态（包含下一日适用的 `overlay_exposure`）

落库时对应四张表：

- `allweather_state_daily`
- `allweather_position_daily`
- `allweather_pnl_daily`
- `allweather_trade_ledger`

盘中预估只返回 JSON，不写上述四张表。

---

## 2. 状态模型

### 组合状态

| 状态 | 含义 |
|---|---|
| `cash` | 空仓/现金 |
| `attack` | 进攻组合 |
| `defense` | 防御组合 |

### 市场状态

| 状态 | 判定 |
|---|---|
| `bear` | 危险象限且：进攻/现金转入时 `up_ratio_ma10 > 0.35`；已在防御中时 `up_ratio_ma10 > 0.30`（过滤字段缺失时保持原 `risk_condition` 口径） |
| `bull` | 非 `bear`；包括危险象限中触发恐慌出清阈值（新开防御 ≤35%，退出防御 ≤30%） |
| `null` | 宏观数据缺失 |

> 危险象限 = 沪深300 在 MA250 下方且 `breadth60 < 30%`。`ret1_up_ratio` 为当日上涨权益 ETF 占比，
> `up_ratio_ma10` 为其 10 日均值（常态约 50%）。
> 进攻转入防御使用 35% 阈值，避免在恐慌底部新开防御；已在防御中使用 30% 滞回阈值，
> 只有更深恐慌（≤30%）或危险解除才允许在固定节点退出防御，避免 35% 边界附近反复切换。

### 调仓日

- 调仓网格：从 `CORE_ANCHOR` 起每 `REBALANCE_EVERY = 5` 个交易日一个**固定节点**
- `is_due`：当天是否固定节点；只有节点日才执行定期换仓
- 防御触发/恢复等临时切换不会移动后续节点；下一次定期换仓仍回到原网格
- 初始建仓也只在固定节点执行；非节点现金等待，不提前建仓
- `days_since_rebalance`：上次实际调仓日之后、今天（含）之前的交易日数，只用于展示与 segment，不参与 due 判断
- 固定节点与排名构建使用的网格同源；不要再使用“距上次调仓满 5 日”的滚动口径

---

## 3. 每日计算顺序

引擎对每个交易日 D 固定执行以下顺序：

```text
1. 盯市：上一交易日收盘持仓 × D 收盘价
   → day_return / contribution / drifted weights

2. 判宏观：classify_regime(macro)
   → bull / bear / null

3. 决策：今天是否调仓？调到什么状态？
   → Decision(target_state, is_rebalance, reason)

4. 更新 overlay 暴露并构建目标：
   - overlay：`next_exposure = step(prev_state.overlay_exposure, overlay_vol20)`
   - 进攻：top5 + top15 缓冲，等权 × `next_exposure`，剩余为现金
   - 防御：selected top3 + 国债，40/60 逆波动率（不受 overlay 缩放）
   - 数据不足 → blocked_*

5. 执行：在 D 收盘调仓
   - 先卖后买
   - 新增买入必须有 D 的真实价格；卖出可用最近收盘

6. 计算 NAV / 现金 / segment 收益

7. 产出 DayResult
   - 重建/收盘确认：落库
   - 盘中预估：只返回 JSON
```

时间口径非常重要：

- 先让上一交易日持仓赚到 D 的收益
- 再在 D 收盘按目标权重生成买卖
- D 收盘后的持仓 = 目标持仓
- 不使用 D 之后的数据

---

## 4. 决策表

| 上一状态 | 宏观 | 是否固定节点 | 动作 | 目标状态 | reason |
|---|---|---|---|---|---|
| 任意 | 缺失 | - | 不调仓，保持原状态 | 原状态 | `blocked_macro_missing` |
| `cash` | `bull` | 是 | 建仓 | `attack` | `initial_buy` |
| `cash` | `bear` | 是 | 建仓 | `defense` | `initial_buy` |
| `cash` | 任意 | 否 | 保持现金 | `cash` | `initial_hold` |
| `attack` | `bear` | - | **立即切防御** | `defense` | `defense_enter` |
| `attack` | `bull` | 是 | 进攻换仓 | `attack` | `attack_rotate` |
| `attack` | `bull` | 否 | 持有 | `attack` | `attack_hold` |
| `defense` | `bear` | 是 | 防御换仓 | `defense` | `defense_rebalance` |
| `defense` | `bear` | 否 | 持有 | `defense` | `defense_hold` |
| `defense` | `bull` | 是 | 切回进攻 | `attack` | `defense_exit` |
| `defense` | `bull` | 否 | **仅提示，不切换** | `defense` | `defense_hold_bull` |
| 未知 | 任意 | - | 不调仓 | 原状态 | `blocked_unknown_state` |

三条容易混淆的规则：

1. **牛 → 熊：立即切防御**，不管今天是不是固定节点。
2. **熊 → 牛：不立即切回进攻**。如果今天不是固定节点，只提示“宏观已转牛，等待调仓日”；持仓仍是防御。
3. **宏观不变：只有固定节点才换仓**，其余时间持有；临时切换不会改变后续节点。

---

## 5. 目标构建

### 进攻目标

- 输入：已落库的进攻排名（`ranking_daily`，`status=ok`）
- 规则：持有排名前 5；已持有且排名在前 15 的继续保留；空位按排名补足
- 权重：等权 × 当日生效的 overlay 进攻暴露系数；未被缩放的部分留作现金
- 阻断条件：
  - 排名缺失/为空/失败
  - 排名不连续（rank 有缺口）
  - 目标里没有任何可在 D 收盘成交的代码

### 进攻暴露 overlay（allweather-v3）

> 规则来源：独立 clean-room 设计（仅使用 2020-12-31 前数据）并在 2024-09-24 之后做冻结后样本外验证。它只调整进攻权益暴露，不改变宏观状态机、选基排名或防御规则。

#### 参数

| 参数 | 值 | 说明 |
|---|---:|---|
| 波动率窗口 | 20 个交易日 | 已实现波动率窗口 |
| `VOL_LOW` | 20% | 年化波动率不高于此值时目标暴露 100% |
| `VOL_HIGH` | 35% | 年化波动率不低于此值时目标暴露为底仓 |
| `FLOOR` | 20% | 最低进攻底仓 |
| `MAX_DECREASE` | 20 个百分点/日 | 单日最大减仓幅度 |
| `MAX_INCREASE` | 10 个百分点/日 | 单日最大恢复幅度 |
| `DEFAULT_EXPOSURE` | 100% | 初始暴露 / 波动率不足时的默认目标 |

#### 信号计算与伪代码

```text
# 1) 收盘后计算年化 20 日已实现波动率（样本标准差 ddof=1）
hs300_closes: index_daily(code='000300')，缺失日期用 fact_macro_daily.hs300_close 补缺
returns = 相邻可用收盘价的日收益
vol20[D] = std(最近 20 个 returns, ddof=1) * sqrt(252)

# 2) 目标暴露（stress 截断到 [0, 1]）
stress = clip((vol20 - 0.20) / (0.35 - 0.20), 0, 1)
target_exposure = 0.20 + 0.80 * (1 - stress)

# 3) 每日 D 收盘后更新给下一交易日使用的暴露
next_exposure[D] = round(prev_exposure
    + clip(target_exposure[D] - prev_exposure, -0.20, +0.10), 8)
# 等价于：单日最多减 0.20、最多加 0.10，且约束到 [0, 1]
```

时间口径：

- `D` 日实际持仓使用的暴露 `overlay_exposure_start` 是上一交易日收盘后已确定的 `E[D]`；
- `D` 日收盘后计算的 `next_exposure` 变成 `E[D+1]`，记在 `allweather_state_daily.overlay_exposure`，供次日使用；
- `D` 日使用的信号是 `T-1` 收盘后确定的波动率（信号日期 `D-1`），不读取 `D` 之后数据；
- 冷启动（没有断点、从 `CORE_ANCHOR` 重建）时，`E[first_day]` 由数据库内沪深300完整历史严格因果预热得到（从 2002 年起逐日按同一公式递推，早期数据不足时默认 1.0），与增量续跑的 checkpoint 一致；
- 数据不足或波动率不可得时目标暴露按 100% 处理，暴露仍按步长约束移动；
- 数值固定到 8 位小数，保证全量重建与断点续跑一致。

#### 账户映射与执行

- **固定调仓节点进入进攻**：
  - `target_weights[c] = round((1 / 5) * next_exposure, 8)`；
  - 剩余 `1 - next_exposure` 自动留作现金（`cash_weight`）；
  - 进攻 top5 的选择与缓冲带规则不变。
- **非固定调仓日（`is_rebalance = false`）处于进攻状态**：
  - 若 `next_exposure` 与当前持仓合计权重不同，按当前进攻持仓的相对权重等比缩放到 `next_exposure`；
  - 使用收盘价执行，生成交易记录，`trade.reason = "overlay_adjust"`（展示为“进攻暴露风控调整”）；
  - 不改变 `is_rebalance`、`reason`、`last_rebalance_date` 与 segment 边界；
  - 当日 `day_return` 仍按盘前持仓（即 `overlay_exposure_start`）计算，收盘后再调到新暴露；
  - 当日超出/不足现金部分按 0% 收益现金处理。
- **防御 / 现金状态**：
  - 持仓权重不受 overlay 缩放，继续使用防御 40/60 或现金规则；
  - 信号暴露仍逐日更新并记录，供退出防御重新进入进攻时使用。
- **阻断日**：若当日因宏观/排名缺失被 blocked，不执行 overlay 调仓，保持原持仓并记录 `data_status = blocked`。

#### 数据与接口字段

`allweather_state_daily` 新增列（旧库通过 `ensure_schema()` 自动迁移）：

| 字段 | 含义 |
|---|---|
| `overlay_exposure_start` | 当日盘前实际适用的进攻暴露系数 |
| `overlay_exposure` | 当日收盘后 / 下一交易日适用的暴露系数（`state_after.overlay_exposure`） |
| `overlay_vol20` | 当日信号使用的沪深300 20 日年化波动率 |

这些字段同时出现在：

- `GET /api/allweather/days` 与 `/api/allweather/days/{date}`；
- `GET /api/records/overview` 每日行；
- Today 的 official / preview 响应；
- 记录页弹窗/tooltip、全天候日度列表/详情、Today 策略卡（页面显示“进攻暴露系数”）。

#### 代码位置

| 文件 | 职责 |
|---|---|
| `app/finance/allweather/engine/overlay.py` | 纯函数：波动率序列、目标暴露、步长、冷启动暴露序列 |
| `app/finance/allweather/engine/step.py` | 每日暴露更新、调仓目标缩放、非节点 `overlay_adjust` |
| `app/finance/allweather/engine/attack.py` | 等权权重与按暴露缩放 |
| `app/finance/allweather/data/facts.py` | 读取沪深300收盘价、计算 `vol20` 与冷启动 `overlay_exposure_for_day` |
| `app/finance/allweather/data/store.py` | 新字段建表/迁移/落库/断点读取 |
| `app/finance/allweather/runtime/pipeline.py` | 冷启动初始化 overlay 暴露 |
| `app/finance/allweather/runtime/preview.py` | 盘中预估沿用最近已结算波动率并输出新字段 |
| `app/finance/allweather/runtime/official.py` | 最近正式记录输出新字段 |
| `app/application/queries/records.py` | 记录页读模型输出新字段 |

#### 验证摘要

- 设计期（2015—2018）：overlay 毛收益 CAGR 7.70%、Sharpe 0.56、最大回撤 -21.59%，基准为 1.16% / 0.17 / -44.88%；
- 内部验证期（2019—2020）：overlay 毛收益 CAGR 44.98%、Sharpe 1.96、最大回撤 -11.19%，基准为 51.86% / 1.86 / -14.32%；
- 冻结后 924 样本外验证（2024-09-24 至 2026-12-15）：overlay CAGR 60.82%、Sharpe 1.90、最大回撤 -13.42%，基准为 59.66% / 1.64 / -20.59%；2018 后全区间 Sharpe 1.24 vs 1.16，最大回撤 -21.59% vs -21.61%；
- 验证只说明历史样本内的风险收益取舍，不保证未来收益；任何参数变动必须提升 `ALLWEATHER_RULE_VERSION` 并重新回测/重建。

### 防御目标

- 输入：已落库的防御排名明细（`selected` + `vol`）
- 规则：selected top3；40% 动态权益（逆波动率）+ 60% 国债
- 单票上限：动态权益的 50%（总组合 30%）
- 防御排名缺失/为空/失败：目标退化为 100% 国债，这是可执行的防御状态，不算 blocked

### 阻断与降级

| 情况 | 处理 |
|---|---|
| 宏观缺失 | 不调仓，保持原状态，`data_status=blocked` |
| 进攻排名缺失/为空/缺口 | 不调仓，保持原状态，`data_status=blocked` |
| 防御排名缺失/失败 | 目标用 100% 国债，可执行 |
| 目标没有可成交代码 | 不调仓，保持原状态，`blocked_price_missing` |
| 价格 stale | 照常计算，标记 `prices_stale`；非调仓日 `data_status=degraded`，调仓日按执行结果判定 |
| 排名版本/qfq 版本不一致 | 该日排名 `status=failed`；官方运行因 facts 未 settled 被拒绝；重建时引擎按 blocked 处理，不调仓 |

---

## 6. 收益与执行

### 盯市

```text
单只收益 = 当日收盘 / 期初收盘 - 1
单只贡献 = 期初权重 × 单只收益
组合日收益 = Σ 单只贡献
```

权重漂移：

```text
新权重 = 期初权重 × (1 + 单只收益) / (1 + 组合日收益)
```

### NAV

```text
nav = nav_start × (1 + day_return)
```

### 调仓

- 在 D 收盘执行，生成模拟买卖记录
- 先卖后买
- 新增买入必须 D 有真实行情；拿不到则跳过并记录 `target_price_missing`
- 已持有标的减仓/清仓可用最近收盘
- 当前账本**不计佣金和滑点**；回测里的成本参数不在本引擎内

### Segment

- 每次调仓会关闭当前 segment，记录 `closed_segment_return`
- 新 segment 从调仓日的 NAV 开始
- 用于展示“本段进攻/防御收益”

---

## 7. 三种运行模式

| 模式 | 输入来源 | 状态来源 | 是否写官方表 |
|---|---|---|---|
| **重建（Rebuild）** | 已落库的历史 settled facts | 上一日 checkpoint；必须从锚点或有效断点开始 | 是，逐日写入 |
| **盘中预估（Preview）** | 盘中宏观 + 最近可用排名 + 实时行情 | 上一官方 checkpoint | 否，只返回 JSON |
| **收盘确认（Official）** | 今日 settled facts | 上一官方 checkpoint | 是，upsert 今日记录 |

### 共同点

- 都调用同一个 `step_day(prev_state, facts)`
- 都先盯市，再判宏观，再决策，再构建目标，再执行
- 都使用同样的决策表和目标规则

### 不同点

- **输入装配**：重建从 DB 读历史；盘中从 snapshot/实时行情拼；收盘从 DB 读 settled facts
- **状态来源**：重建是逐日 checkpoint；盘中和收盘都是上一官方状态
- **落库**：重建/收盘写官方表；盘中不写
- **数据质量**：盘中可能有 `macro_carried`、`ranking_carried`、`prices_stale`；收盘要求 settled

### 盘中预估的边界

- 它是“如果今天现在收盘，组合会怎样”的模拟
- 可以提示“是否需要操作”，但不是正式记录
- 不能把 preview 的结果写进 `allweather_*`
- 不能用 preview 的结果作为下一交易日的 checkpoint

---

## 8. 拼接（Append / Upsert）规则

收盘确认模式 = 上一官方状态 + 今日 settled facts → 今日 DayResult → 追加到持久库。

必须满足：

1. `today` 是交易日
2. `previous` 是上一交易日，且 `previous` 的官方记录存在
3. 今日 facts 已 settled（宏观、进攻排名、防御排名、指数）
4. 前一日状态与当前日期连续

写入规则：

- 按 `date` upsert `allweather_state_daily`
- 按 `(date, code)` upsert `allweather_position_daily`
- 按 `(date, code)` upsert `allweather_pnl_daily`
- 按 `(date, seq)` upsert `allweather_trade_ledger`
- 同一天重跑覆盖当天，不改历史
- 失败不推进 watermark；从失败步骤重试

禁止：

- 缺前一日状态时静默拼接
- 用盘中 preview 覆盖官方记录
- 用新的 qfq 基准重算历史却不更新 `qfq_revision`

---

## 9. 派生指标：周度 / 五日节点

后续如果要基于全天候日度记录生成周度/五日节点指标，规则如下。

### 两种周期不是一回事

| 周期 | 定义 | 用途 |
|---|---|---|
| 自然周 | 周一到周五（实际取周内交易日） | 周度收益、周报 |
| 五日节点 | 从 `CORE_ANCHOR` 起每 5 个交易日一个节点 | 与调仓网格对齐 |

**不要假设自然周等于五日节点。**

### 三种链路如何更新派生指标

| 链路 | 行为 |
|---|---|
| 重建 | 按周期重算，覆盖已有周期记录 |
| 盘中 | 只更新当前周期的 provisional 值，不写 final |
| 收盘确认 | 更新当前周期；如果跨入新周期则 insert 新记录 |

### 写入规则

- 唯一键：`(period_type, period_key)`
- 当前周期：update
- 新周期：insert
- 周期结束后：状态从 provisional → final
- 幂等：同一周期重跑覆盖
- 数据源：只读官方 `allweather_*` 日度记录；盘中 provisional 数据不能作为 final 的来源

建议字段：

| 字段 | 含义 |
|---|---|
| `period_type` | `week` / `node5` |
| `period_key` | 周标识 / 节点序号 |
| `start_date` / `end_date` | 周期边界 |
| `status` | `provisional` / `final` |
| `as_of_date` | 数据截止日 |
| `nav_start` / `nav_end` | 周期起止 NAV |
| `period_return` | 周期收益 |
| `max_drawdown` | 周期最大回撤 |
| `rebalances` / `trades` | 调仓/交易次数 |

---

## 10. 代码变更检查清单

以后改代码时，逐条确认：

- [ ] 引擎保持纯函数，不 import 数据库/FastAPI/网络
- [ ] 重建、盘中、收盘三种模式共用 `step_day`
- [ ] 防御排名打分不依赖宏观；宏观只作为全天候输入/展示上下文
- [ ] 进攻排名不依赖宏观
- [ ] 宏观、进攻排名、防御排名是兄弟关系；全天候是它们的汇合点
- [ ] 重建模式保证 checkpoint 连续；不从中途无断点开始
- [ ] 收盘确认模式只 append/upsert 当天，不动历史
- [ ] 盘中模式只返回 JSON，不写官方表
- [ ] 规则版本、qfq 版本、data_through 随结果落库
- [ ] 周度/五日节点是独立消费者，不塞进 `step_day`
- [ ] 派生指标区分 provisional 和 final

---

## 11. 一句话记忆

> **全天候 = 盯市 → 判宏观 → 决策 → 建目标 → 收盘执行。**  
> **重建/盘中/收盘共用这一套，只是输入和落库不同。**  
> **牛转熊立即切防御；熊转牛等调仓日；宏观不变只看调仓日。**  
> **拼接 = 上一官方状态 + 今日 settled facts → upsert 今天，不动历史。**
