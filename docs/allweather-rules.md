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
| `macro` | `risk_condition`、`breadth60`、`hs300_below_ma250`、`up_ratio_ma10` | 只读宏观事实；`up_ratio_ma10` 直接读取 `fact_macro_daily.up_ratio_ma10`（宏观回填/盘后 patch/盘中快照写入，引擎不再动态滚动计算）；缺失时引擎保持原状态 |
| `attack ranking` | 进攻排名 `ranks` / `status` | 进攻目标来源 |
| `defense ranking` | 防御候选 `selected` / `vol` / `status` | 防御目标来源 |
| `quotes` | 每只 ETF 的收盘价、价格日期、是否 stale | 盯市与调仓价格 |
| `calendar` | 交易日序列 | 判断当天是否为 S6.4.0 轮动节点/允许建仓日 |
| `names` | 代码 → 名称 | 展示与交易记录 |
| `qfq_revision` | 前复权基准版本 | 保证输入口径一致 |
| `overlay_vol20` | 沪深300 20 日已实现年化波动率 | 由宏观事实回填写入 `fact_macro_daily.hs300_vol20`；全天候读取原始事实后，由策略层按波动率参数计算暴露路径；严格截至当日收盘，旧库字段为空时回退 `index_daily` 重算；供进攻暴露 overlay 使用 |
| `split_trigger` / `split_penalized_codes` | 拆分 T+1 触发标记与当日命中惩罚代码集合 | 事实层从拆分风险序列计算；仅用于 v7 进攻 `split_clean` 执行规则 |
| `split_consensus_*` | L2 多经理拆分共识保护开关、行业、命中代码与两腿乘数 | 事实层从 `split_consensus_data` 计算；仅用于 v8 固定节点/`split_clean` 进攻目标缩放 |

### 输出

`DayResult` 是引擎的唯一输出，包含：

- `state_before` / `state`：调仓前后状态（`attack` / `defense` / `cash`）
- `regime`：`bull` / `bear` / `null`
- `is_rebalance` / `reason`：是否调仓、原因
- `nav_start` / `nav` / `day_return` / `contribution_sum`
- `positions` / `pnl` / `trades`
- `data_status` / `data_note` / `skipped`
- `overlay_exposure_start` / `overlay_exposure` / `overlay_vol20`：当日开始/收盘后的波动率暴露路径信号与信号波动率（v4 信号每天更新，但仅在固定 5 日进攻节点执行）
- `theme_risk_multiplier`：行业/主题 ETF 份额过热结构乘数（0.5–1.0，v5），节点目标再乘以该值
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

### 市场状态（牛熊判定政策，属于策略层）

**三层结构**：① 宏观事实（`fact_macro_daily`，纯事实、无策略观点）→ ② 日历节点（轮动/允许日，机械判断）→ ③ 策略生成（把宏观事实解释成 bull/bear 的**判定政策** + 决策表）。滞回住在第 ③ 层：市场不知道自己有没有持仓，"危险象限算不算熊"是策略进出偏好，因此 `step_day` 接受 `regime_policy` 注入，各策略自带口径、互不污染。

全天候执行口径 `hysteresis_regime(macro, prev_state)`：

| 状态 | 判定 |
|---|---|
| `bear` | 危险象限且：进攻/现金转入时 `up_ratio_ma10 > 0.35`；已在防御中时 `up_ratio_ma10 > 0.30`（过滤字段缺失时保持原 `risk_condition` 口径） |
| `bull` | 非 `bear`；包括危险象限中触发恐慌出清阈值（新开防御 ≤35%，退出防御 ≤30%） |
| `null` | 宏观数据缺失 |

> 危险象限 = 沪深300 在 MA250 下方且 `breadth60 < 30%`。`ret1_up_ratio` 为当日上涨权益 ETF 占比，
> `up_ratio_ma10` 为其 10 日均值（常态约 50%），落库在 `fact_macro_daily.up_ratio_ma10`，盘中采样落库在 `fact_macro_intraday.up_ratio_ma10`。
> 进攻转入防御使用 35% 阈值，避免在恐慌底部新开防御；已在防御中使用 30% 滞回阈值，
> 只有更深恐慌（≤30%）或危险解除才允许在偶数允许转攻日退出防御，避免 35% 边界附近反复切换。
> 30%~35% 是滞回灰区：同一读数下，进攻看到"牛（出清豁免）"、防御看到"熊（不许退）"——这是刻意设计的不对称（进防门槛 35%、出防门槛 30%），不是矛盾。

牛攻熊空口径 `raw_danger_regime(macro)`：危险象限即 `bear`，无恐慌出清豁免、不看持仓；对应"熊市必须空仓"的策略语义。

### 调仓日（S6.4.0）

- 轮动网格：从 `CORE_ANCHOR` 起，`REBALANCE_EVERY = 6`、`REBALANCE_OFFSET = 4`；即交易日序号减锚点后除以 6 余 4 的交易日为轮动节点（首个节点 `2015-01-09`）
- `is_due`：当天是否为轮动节点；同状态轮动（进攻轮动、防御再平衡）只在轮动节点执行
- 建仓/转攻网格：`ENTRY_EVERY = 2`、`ENTRY_OFFSET = 0`；交易日序号减锚点为偶数的日子（`2015-01-05`、`2015-01-07`、`2015-01-09`…）为允许建仓/转攻日
- `allow_entry`：当天是否为偶数允许建仓/转攻日；初始建仓与防御转攻只在允许日执行
- 牛转熊仍立即切换；防御触发/恢复等临时切换不会移动后续轮动或建仓节点
- `days_since_rebalance`：上次实际调仓日之后、今天（含）之前的交易日数，只用于展示与 segment，不参与 due 判断
- 轮动节点与排名构建使用的网格同源；不要再使用“距上次调仓满 N 日”的滚动口径

---

## 3. 每日计算顺序

引擎对每个交易日 D 固定执行以下顺序：

```text
1. 盯市：上一交易日收盘持仓 × D 收盘价
   → day_return / contribution / drifted weights

2. 更新仓位缩放信号（每日更新，不产生交易）：
   - overlay：`next_path = step(prev_state.overlay_exposure, overlay_vol20)`
   - 主题结构乘数：`theme_risk_multiplier`（策略层由原始份额增长事实计算）
   - 有效进攻暴露：`effective_attack_exposure = round(next_path * theme_multiplier, 8)`

3. 判宏观：regime_policy(macro, prev_state)（策略层注入的判定政策，默认全天候滞回）
   → bull / bear / null

4. 决策：今天是否调仓？调到什么状态？
   → Decision(target_state, is_rebalance, reason)

5. 按需构建目标（仅调仓日）：
   - 进攻（轮动节点、偶数建仓/转攻日或 `split_clean`）：top5 + top15 缓冲，等权 × `effective_attack_exposure`，剩余为现金
   - 防御：selected top3 + 国债，40/60 逆波动率（不受 overlay 缩放）
   - 数据不足 → blocked_*

6. 执行：在 D 收盘调仓
   - 先卖后买
   - 新增买入必须有 D 的真实价格；卖出可用最近收盘

7. 计算 NAV / 现金 / segment 收益

8. 产出 DayResult
   - 重建/收盘确认：落库
   - 盘中预估：只返回 JSON
```

时间口径非常重要：

- 先让上一交易日持仓赚到 D 的收益
- 再在 D 收盘按目标权重生成买卖
- D 收盘后的持仓 = 目标持仓
- 不使用 D 之后的数据

### 引擎代码结构

引擎位于 `app/finance/allweather/engine/`，纯函数、不读数据库；`step.py` 只做顺序编排：

```text
engine/
  models/
    facts.py        # Quote / MacroDay / AttackDay / DefenseDay / DayFacts 输入事实
    state.py        # Holding / EngineState / initial_state / 状态常量
    result.py       # Decision / Target / Trade / PnlRow / DayResult 输出对象
  calendar.py       # CORE_ANCHOR 固定五日网格、交易日计数
  regime.py         # 牛熊判定政策：hysteresis_regime（全天候 35/30 滞回）/ raw_danger_regime（裸危险象限）
  factors/
    volatility.py   # 原始因子：hs300 20 日已实现年化波动率
    theme.py        # 原始因子数学：分位、分位映射、尾随平滑
  sizing.py         # 策略层参数：波动率暴露路径、主题风险乘数、有效进攻暴露
  decision.py       # 状态机与节点决策表（是否调仓、目标状态、reason）
  targets/
    attack.py       # 进攻 top5 + top15 缓冲、等权、按暴露缩放
    defense.py      # 防御 selected top3 + 国债 40/60
    builder.py      # 按目标状态分发目标构建与可执行性校验
  execution/
    valuation.py    # 盯市、持仓自然漂移
    trades.py       # 可执行目标过滤、先卖后买交易清单
    rebalance.py    # 收盘换仓与权重/现金 8 位小数归一化
  accounting.py     # segment 收益与 data_note 拼接
  step.py           # 唯一入口 step_day：主方法只编排子方法，子方法按流程顺序定义
```

`step.py` 的主方法 `step_day` 只依次调用子方法：`_mark_day`（盯市）→ `_update_signals`（仓位缩放信号）→ `_classify_market`（判牛熊）→ `_decide_today`（节点与状态机决策）→ `_plan_target`（构建目标）→ `_execute_rebalance` / `_drift_holdings`（调仓或漂移）→ `_build_state_after` / `_build_day_result`（状态与结果）；打开主方法即可看到全天流程，点进对应子方法即可看该阶段细节。

旧模块路径 `overlay.py`、`theme_overlay.py`、`ledger.py`、`attack.py`、`defense.py` 兼容导出层已删除（2026-12-29），规则实现唯一落点为上述新模块（`factors/`、`sizing.py`、`execution/`、`targets/`），引用一律直连真实模块。

---

## 4. 决策表

| 上一状态 | 宏观 | 轮动节点 `is_due` / 允许日 `allow_entry` | 动作 | 目标状态 | reason |
|---|---|---|---|---|---|
| 任意 | 缺失 | - | 不调仓，保持原状态 | 原状态 | `blocked_macro_missing` |
| `cash` | `bull` | `allow_entry=是` | 建仓 | `attack` | `initial_buy` |
| `cash` | `bear` | `allow_entry=是` | 建仓 | `defense` | `initial_buy` |
| `cash` | 任意 | `allow_entry=否` | 保持现金 | `cash` | `initial_hold` |
| `attack` | `bear` | - | **立即切防御** | `defense` | `defense_enter` |
| `attack` | `bull` | `is_due=是` | 进攻轮动 | `attack` | `attack_rotate` |
| `attack` | `bull` | `is_due=否` | 持有 | `attack` | `attack_hold` |
| `attack` | `bull` | `is_due=否`，且拆分 T+1 命中当前持仓 | **立即 clean 换仓** | `attack` | `split_clean` |
| `defense` | `bear` | `is_due=是` | 防御再平衡 | `defense` | `defense_rebalance` |
| `defense` | `bear` | `is_due=否` | 持有 | `defense` | `defense_hold` |
| `defense` | `bull` | `allow_entry=是` | 切回进攻 | `attack` | `defense_exit` |
| `defense` | `bull` | `allow_entry=否` | **仅提示，不切换** | `defense` | `defense_hold_bull` |
| 未知 | 任意 | - | 不调仓 | 原状态 | `blocked_unknown_state` |

容易混淆的规则：

1. **牛 → 熊：立即切防御**，不管今天是不是轮动/建仓节点。
2. **熊 → 牛：不立即切回进攻**，等待下一个偶数允许转攻日（`allow_entry`）；非允许日只提示“宏观转牛，等待允许转攻日退出防御”。
3. **同状态轮动/防御再平衡：只看 6 日轮动节点**（序号余 4）；临时切换不会改变后续节点。
4. **拆分 T+1 命中进攻持仓**：有效拆分事件 T+1 当天若仍为进攻持有（非轮动节点、非熊市），且当前持仓命中行业或小宽基拆分惩罚，当日收盘立即执行 `split_clean`；从持仓与候选排名中同时剔除命中惩罚的代码，再按正常 TOP5/前 15 缓冲带补足，仍按当前 `overlay_exposure × theme_risk_multiplier` 缩放；后续轮动节点不变。

### 人话版决策流水线（与 `engine/decision.py` 的 return 顺序严格一致）

每天收盘只做一次翻译，然后走当前持仓对应的问题清单，**命中第一个"是"就干活，走到底就持有不动**。

**先翻译（10 秒）**：

```
判熊 = 危险象限(HS300<MA250 且 breadth60<30%) 且 up10 > 本侧线
本侧线：进攻用 35%，防御用 30%
（危险但 up10 ≤ 线 = 恐慌出清 = 不算熊；up10 缺失按判熊处理）
```

**再走流水线**：

```
【进攻】—— 从头到尾跟偶数日无关
│
├─① 判熊？ ──────────── 是 → ⚡ 当天切防御（defense_enter）
│                        唯一不看日历的路，收盘就跑
│                          否 ↓
├─② 换仓日 i%6==4？ ──── 是 → 🔁 换票（attack_rotate）
│                        重选TOP5；还在前15名的旧票不动
│                        危险但出清的日子照样走到这
│                          否 ↓
├─③ 拆分T+1打到持仓？ ── 是 → ⚠️ 插队换仓（split_clean）
│                        剔除被惩罚的票，按当日排名补足TOP5
│                          否 ↓
└─④ 持有不动（attack_hold，持仓随价格漂移）


【防御】
│
├─① 判熊？ ──是──→ 换仓日 i%6==4？
│                  ├─ 是 → 🔁 防御再平衡（defense_rebalance，top3逆波动+国债）
│                  └─ 否 → 持有不动（defense_hold）
│         注意：防御的熊线是 30%，up10≤30% 不算熊，往下走
│
│        否（象限解除 或 出清）↓
├─② 偶数日 i%2==0？ ──── 是 → 🏃 切进攻（defense_exit）
│                        买入前 ×波动率×主题×共识 三层阀门
│                          否 ↓
└─③ 持有不动（defense_hold_bull，顶多提示"宏观转牛，等偶数日"）


【现金】—— 全天候只在 2015 年首日用一次；牛攻熊空熊市常驻
│
├─ 判熊？ ─是─→ 全天候：偶数日建防御仓（initial_buy）
│              牛攻熊空：持有不动，永远等牛（bear_cash_hold）
│         └─否─→ 两者相同：偶数日建进攻仓，奇数日持有不动（initial_hold）
```

**口诀**：进攻四步"跑、换、插、睡"；防御三步"守、等、睡"。
一句话读法：**熊只挡一条路（当天逃），非熊只开两扇门（%6 换票、偶数跨态）；35/30 决定你离门有多远，日历决定门哪天开。**

---

## 5. 目标构建

### 进攻目标

- 输入：已落库的进攻排名（`ranking_daily`，`status=ok`）
- 规则：持有排名前 5；已持有且排名在前 15 的继续保留；空位按排名补足
- 权重：等权 × 固定节点（以及 `split_clean` 触发日）时的 overlay 暴露路径信号；未被缩放的部分留作现金
- `split_clean` 日：先剔除当日命中拆分惩罚的已持仓与候选代码，再按同一 TOP5/前15缓冲带规则补足目标
- 阻断条件：
  - 排名缺失/为空/失败
  - 排名不连续（rank 有缺口）
  - 目标里没有任何可在 D 收盘成交的代码

### 进攻暴露 overlay（allweather-v4：每日信号路径，5 日节点执行）

> 规则来源：独立 clean-room 设计（仅使用 2020-12-31 前数据）并在 2024-09-24 后做冻结后样本外验证；后续基于资金门槛与换手约束，将执行频率改为只在固定 5 日进攻节点执行（v4）。它只调整进攻权益暴露，不改变宏观状态机、选基排名或防御规则。

#### 参数

| 参数 | 值 | 说明 |
|---|---:|---|
| 波动率窗口 | 20 个交易日 | 已实现波动率窗口 |
| `VOL_LOW` | 20% | 年化波动率不高于此值时目标暴露 100% |
| `VOL_HIGH` | 35% | 年化波动率不低于此值时目标暴露为底仓 |
| `FLOOR` | 20% | 最低进攻底仓 |
| 信号路径每日最大减仓 | 20 个百分点/日 | 仅约束内部暴露信号路径的演化 |
| 信号路径每日最大恢复 | 10 个百分点/日 | 仅约束内部暴露信号路径的演化 |
| `DEFAULT_EXPOSURE` | 100% | 初始暴露 / 波动率不足时的默认目标 |

#### 信号路径计算

```text
vol20[D] = std(HS300 最近 20 个日收益, ddof=1) * sqrt(252)
stress = clip((vol20[D] - 0.20) / (0.35 - 0.20), 0, 1)
target_exposure[D] = 0.20 + 0.80 * (1 - stress)

# 每日收盘后只更新信号路径，不因此产生交易
next_path_exposure[D] = round(prev_path_exposure
    + clip(target_exposure[D] - prev_path_exposure, -0.20, +0.10), 8)
```

- 信号路径每日照常更新（含 defensive/cash 状态），但只作为**目标暴露路径**；
- 冷启动时从数据库内沪深300完整历史严格因果预热，数据不足默认暴露 1.0；
- 数值固定到 8 位小数，保证全量重建与断点续跑一致。

#### 账户映射与执行（只在固定 5 日节点）

- **固定调仓节点进入/换仓进攻（`initial_buy` / `attack_rotate` / `defense_exit`）**：
  - `target_weights[c] = round((1 / 5) * next_path_exposure, 8)`；
  - 剩余 `1 - next_path_exposure` 留作现金；
  - 进攻 top5 的选择与 top15 缓冲带规则不变；
  - 只在此时按路径暴露一次性调整仓位。
- **非固定调仓日**：
  - **不因为 overlay 产生任何交易**；持仓权重随价格自然漂移，现金权重同步漂移；
  - 不再有 v3 的 `overlay_adjust` 日间缩放交易（旧 v3 历史数据中可能保留该原因，v4 不再产生）。
- **防御 / 现金状态**：
  - 持仓不受 overlay 缩放，继续使用防御 40/60 或现金规则；
  - 信号路径仍逐日更新并记录，供退出防御重新进入进攻时在固定节点使用。
- **阻断日**：因宏观/排名缺失 blocked 时保持原持仓；`data_status = blocked`。

#### 数据与接口字段

`allweather_state_daily` 列（旧库经 `ensure_schema()` 迁移）：

| 字段 | 含义 |
|---|---|
| `overlay_exposure_start` | 当日开始时的暴露路径信号值 |
| `overlay_exposure` | 当日收盘后更新、下一交易日适用的暴露路径信号值（`state_after.overlay_exposure`） |
| `overlay_vol20` | 当日信号使用的沪深300 20 日年化波动率 |

> 注意：v4 的 `overlay_exposure` 是**路径信号**，不是账户实际进攻权重。实际进攻权重只在固定 5 日节点对齐到该信号；节点之间随行情漂移。进攻状态下实际收盘权益权重可由 `1 - cash_weight` 得到；防御状态不适用。

#### 代码位置

| 文件 | 职责 |
|---|---|
| `app/finance/allweather/engine/factors/volatility.py` | 原始波动率因子：20 日已实现年化波动率序列与因果取值 |
| `app/finance/allweather/engine/sizing.py` | 策略层纯函数：目标暴露、步长、冷启动暴露路径、主题乘数与有效暴露 |
| `app/finance/allweather/engine/decision.py` | 状态机与固定节点决策表 |
| `app/finance/allweather/engine/step.py` | 每日编排：路径更新；固定节点目标按路径缩放；非节点不产生 overlay 交易 |
| `app/finance/allweather/engine/targets/attack.py` | 等权权重与按暴露缩放 |
| `app/finance/allweather/data/facts.py` | 读取沪深300收盘价、计算 `vol20` 与冷启动路径 |
| `app/finance/allweather/data/store.py` | 新字段建表/迁移/落库/断点读取 |
| `app/finance/allweather/runtime/pipeline.py` | 冷启动初始化 overlay 路径 |
| `app/finance/allweather/runtime/preview/` | 盘中预估子包：`runner.py` 主流程编排 `facts.py`（类型化 `PreviewRequest` → `DayFacts`）→ `step_day` → `payload.py` 输出 `PreviewResult`；`models.py` 固化请求/结果结构，仅在 `from_payloads` / `to_dict` 边界转换 dict；沿用最近已结算波动率并输出字段 |
| `app/finance/allweather/runtime/official.py` | 最近正式记录输出字段 |
| `app/application/queries/records.py` | 记录页读模型输出字段 |

#### 验证摘要（v4 路径执行口径）

- 2015—2020：overlay 毛收益 CAGR 20.68%、Sharpe 1.20、最大回撤 -20.81%，基准为 15.82% / 0.72 / -44.88%；
- 924 后（2024-09-24 至 2026-12-15）：overlay CAGR 69.24%、Sharpe 2.00、最大回撤 -14.88%，基准为 59.66% / 1.64 / -20.59%；
- 2018 后全区间：overlay CAGR 29.00%、Sharpe 1.30、最大回撤 -20.81%、Calmar 1.39，基准为 28.27% / 1.16 / -21.61% / 1.31；
- 注意：5 日节点执行是看到 924 后结果、基于资金门槛与换手约束后做的执行频率调整，不是最初 clean-room 的独立样本外验证；任何参数变动仍需升级规则版本并重新回测/重建。

### 行业/主题 ETF 份额过热 overlay（allweather-v5）

> 规则来源：两轮独立 clean-room 验证后冻结的第三轮规则（仅使用 2020-12-31 前数据）；v5 在原波动率暴露路径之外，增加市场级“结构性过热”乘数 `theme_risk_multiplier`（0.5–1.0），两者相乘得到固定 5 日进攻节点的实际目标缩放系数。它只缩放进攻目标权重，不改变选基、宏观状态机或防御规则。

#### 信号定义（严格因果）

- 行业/主题 ETF 池：以静态分类清单同步到 `etf_category` 的 `industry_theme` 分类为准（v6 起不再使用代码关键词列表）；
- T 日收盘（份额按系统既有口径滞后 1 个交易日）：
  - `cur = T-1` 日、`base = T-21` 日；
  - 对两端均有正份额、base 日有正价格的成分 ETF：
    `w_i = shares_i(base) * price_i(base)`，`g_i = shares_i(cur)/shares_i(base) - 1`；
    `G_T = sum(w_i * g_i) / sum(w_i)`（有效成分 < 10 时缺失）；
  - 价格优先 `raw_close`，缺失回退 `close`；
- 对 `G_T` 取过去 250 个交易日（含当日、需连续 250 个有效观测）的因果分位 `R_T`；历史不足默认 `multiplier = 1.0`；
- 映射：
  `R_T <= 0.80` → 1.0；`0.80 < R_T <= 1.0` 线性降至 0.50；
- 再对 multiplier 取 3 个交易日因果尾随均值，得到 `theme_risk_multiplier`。

#### 执行与权重

- 固定 5 日进攻节点上：
  `effective_exposure = round(overlay_exposure * theme_risk_multiplier, 8)`，
  `target_weights[c] = round((1 / 5) * effective_exposure, 8)`，剩余留现金；
- 非节点日、防御/现金状态：不因该乘数产生交易；防御目标不受影响；
- `overlay_exposure` 仍然是沪深300波动率路径信号；`theme_risk_multiplier` 单独记录，实际节点缩放为二者乘积。

#### 数据与接口字段（严格区分事实与策略）

- 宏观事实表只保存**原始事实**（旧库经 `ensure_schema()` 迁移）：
  - `fact_macro_daily.hs300_vol20`：沪深300 20 日已实现年化波动率（信号日收盘口径）；
  - `fact_macro_daily.theme_share_growth20`：行业/主题 ETF 20 日规模加权总份额增长率 `G_T`（严格因果，T-1 与 T-21 份额；有效成分不足 10 只时为 NULL）；
- 策略层参数与变换（`app/finance/allweather/engine/sizing.py`，底层因子数学位于 `factors/theme.py` 与 `factors/volatility.py`）负责把事实转换为仓位约束：
  - `hs300_vol20` → 暴露路径（`20%/35%` 阈值、下限 `20%`、每日 `-20pp/+10pp`）；
  - `theme_share_growth20` → 250 日因果分位 → `R_T <= 0.80` 不罚分、过热线性降至 `0.50` → 3 日因果平滑，得到策略结果 `theme_risk_multiplier`（0.5–1.0）；
  - 上述参数属于策略层、可调整；宏观事实层不保存分位、映射结果或策略乘数。
- 宏观事实回填 `app/finance/macro/build.py` 计算并写入两列原始事实；全天候 `FactsRepository` 读取宏观事实并在策略层计算 `overlay_exposure` / `theme_risk_multiplier`；旧库/旧种子字段为空或当日尚未结算时按实时口径兜底；
- 盘中采样 `fact_macro_intraday` 只记录随行情变化的 `hs300_vol20`（T-1 指数收盘 + 当日实时价），不再记录日线级的 `theme_share_growth20`（份额不会在盘中实时变化）；`theme_share_growth20` 仍由 `fact_macro_daily` 日线事实与 `/api/macro/daily` 提供，不写入盘中采样；
- `allweather_state_daily.theme_risk_multiplier`（REAL，旧库经 `ensure_schema()` 迁移）记录策略当日实际使用值；
- 记录页/全天候日详情/今日预估接口返回策略结果字段；`/api/records/overview` 与 `/api/allweather/days` 包含它；宏观事实分页接口 `/api/macro/daily` 返回两列原始事实。

#### 代码位置

| 文件 | 职责 |
|---|---|
| `app/finance/allweather/engine/factors/theme.py` | 原始因子数学：因果滚动分位、分位映射、尾随均值平滑 |
| `app/finance/allweather/engine/sizing.py` | 策略层参数与变换：`ThemeOverlayPolicy`、`theme_risk_multipliers_from_growth`、`combine_attack_exposure` |
| `app/finance/allweather/data/theme_flow.py` | 从 `etf_category/etf_shares/etf_daily` 因果计算原始事实 `G_T`；保留旧库乘数兜底 |
| `app/finance/macro/build.py` | 计算并写入 `fact_macro_daily.hs300_vol20`、`theme_share_growth20` |
| `app/finance/data/store.py` | 宏观事实新列建表/迁移/落库（移除策略乘数列） |
| `app/finance/allweather/data/facts.py` | 读取宏观事实原始因子，在策略层装成 `DayFacts.overlay_vol20` / `theme_risk_multiplier` |
| `app/finance/allweather/engine/step.py` | 编排节点目标按 `overlay_exposure × theme_risk_multiplier` 缩放并记录 |
| `app/finance/allweather/data/store.py` | 全天候状态新列建表/迁移/落库 |
| `app/finance/allweather/runtime/preview.py` / `official.py` / `app/application/queries/records.py` / `app/api/routers/dictionary/allweather.py` / `app/api/routers/dictionary/macro.py` | 读取与输出字段 |

#### 验证摘要（v5，含 1 日份额滞后）

- 全段 2015-2026：CAGR 25.94%、Sharpe 1.31、最大回撤 -19.43%、Calmar 1.33；v4 为 26.00% / 1.26 / -20.81% / 1.25；
- 2015-2020：22.12% / 1.32 / -19.43% / 1.14；v4 为 20.68% / 1.20 / -20.81% / 0.99；
- 924+：66.31% / 2.06 / -12.13% / 5.47；v4 为 69.25% / 2.00 / -14.89% / 4.65；
- 2021-2024.09：12.13% / 0.73 / -18.98% / 0.64；v4 为 13.29% / 0.76 / -17.99% / 0.74（该段收益/Sharpe 略降，属于保险成本）。

### 行业过热 + 多经理拆分共识双重保护（allweather-v8）

> 规则来源：2026-12-20 在 clean-room v2 数据与本地全量沙盒上验证后冻结的候选；只在固定节点/`split_clean` 的进攻目标构建阶段生效，不改排名、不强制清仓，也不与 v5 `theme_risk_multiplier` 混用字段。

#### 信号定义（严格 T-1）

- 行业主题 ETF 池：主行业取 `etf_industry_exposure` 最大权重行业（无暴露时回退 `etf_category.industry`）；
- 信号日 `S` 只使用 `A=S-1` 及之前的数据：
  - 行业等权指数由该行业活跃行业主题 ETF 日收益等权复利；截至 `A` 的 `r60 >= 15%` 或 `r120 >= 25%`，且活跃 ETF 数 ≥3；
  - 拆分事件：`etf_share_scale.method='split' AND ratio>1`，事件日 `e <= A`，统计 `(A-60, A]` 内去重 ETF 数与去重基金公司数（名称后缀解析）；
  - L2 强预警条件：`ETF 数 >= 3` 且 `基金公司数 >= 2`；L1 仅观察，不触发本保护；
- 同一行业首次触发开启 20 个交易日保护窗口；其后 20 个交易日内再次触发并入同一 episode，间隔超过 20 个交易日才算新 episode。

#### 目标权重（进攻专属）

在既有 `overlay_exposure × theme_risk_multiplier` 缩放之后，对固定节点及 `split_clean` 的进攻目标再应用：

- **整体腿**：全部进攻目标权重 `× 0.80`；
- **行业腿**：目标中命中任一活跃行业暴露 `>= 0.30` 的代码再 `× 0.75`；
- 其余部分留作现金；防御/现金目标不受影响；不移动 5 日节点、不增加换仓日。

#### 数据与字段

- 纯规则：`app/finance/rankings/split_consensus.py`（阈值/窗口/episode 逻辑）；DB 适配：`split_consensus_data.py`（只读原始表，`load_split_consensus_series` 支持区间预加载与单日回看）；
- `FactsRepository.split_consensus_flags()` 返回 `SplitConsensusFlags`；批量任务在 `BatchFactsRepository` 预加载，单日/盘中按日加载；`DayFacts` 携带 active/industries/affected_codes/market_factor/industry_factor；
- `allweather_state_daily` 新增并迁移列：`split_consensus_active`、`split_consensus_industries`、`split_consensus_market_factor`、`split_consensus_industry_factor`；`DayResult`、`/api/allweather/days` 同步输出；`ALLWEATHER_RULE_VERSION = allweather-v8`；
- 规则为冻结口径（0.75 / 0.80 / 20 交易日 / L2），不再按历史回测调参；L1 只做后续观察扩展。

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

### 伴生策略：纯进攻 / 纯防守 / 牛攻熊空（allweather-v9 同步维护）

为了在记录页对比“全天候 vs 纯进攻 vs 纯防守 vs 牛攻熊空”，三个伴生策略复用同一个 `step_day` 纯引擎，不改任何选基/仓位规则：

- **`pure_attack`**：每日把宏观替换为强制牛市（`risk_condition=False, up_ratio_ma10=None`）后再调用 `step_day`；初始现金在偶数允许建仓日建仓后保持 `attack`，按 S6.4.0 轮动，保留波动率 overlay、主题乘数、`split_clean` 与 v8 拆分共识双保护；
- **`pure_defense`**：每日把宏观替换为强制熊市（`risk_condition=True, up_ratio_ma10=None`）后再调用 `step_day`；初始现金建仓后保持 `defense`，沿用 `defense-v6` 的 top3 + 40/60 逆波动与国债目标，按 S6.4.0 轮动节点再平衡；
- **`attack_cash`（牛攻熊空）**：调用 `step_day(..., bear_target=CASH, regime_policy=raw_danger_regime)`——判定政策即裸危险象限（`risk_condition=True` 判熊，无恐慌出清豁免、不看持仓），不再伪造宏观字段：牛市按全天候进攻规则参与（6 日轮动 + 偶数允许建仓/转攻 + overlay / 主题乘数 / `split_clean` / 拆分共识整体腿），宏观转熊当日收盘立即清仓为现金（`cash_enter`），熊市空仓等待（`bear_cash_hold`，即使偶数日也不建仓），转牛后在偶数允许建仓日重新进入进攻（`initial_buy`）；全程不进入防御；`regime` 按其自身裸危险象限口径记录并展示；
- 展示用 `macro` 字段会替换回当日**实际宏观**（`pure_attack` / `pure_defense` 的 `regime` 也替换回当日实际执行口径），避免把强制方向误显示为真实宏观；`overlay_exposure` / `theme_risk_multiplier` 等字段照常记录（防御/现金目标不使用它们）；
- 持久化在独立四张表 `strategy_state_daily` / `strategy_position_daily` / `strategy_pnl_daily` / `strategy_trade_ledger`，主键带 `strategy` 列（`pure_attack` / `pure_defense` / `attack_cash`）；`rule_version` 记录 `allweather-v9`，共享 `allweather_history_revision`；
- **写入链路**：`run_day_if_stale` 在全天候单日写入后调用 `runtime.peers.run_peer_day_if_stale` 追加三个策略；`run_allweather_numpy` 在全量区间写入后调用 `numpy_tasks.peers.run_peer_range_numpy` 同步重建三个策略（`reset` 时先清区间）；缺失历史断点时拒绝中途起跑，提示先全量重建；
- **记录页**：`/api/records/overview` 在每个全天候行附 `pure_attack_nav` / `pure_defense_nav` / `attack_cash_nav`；`/api/records/strategies/{pure_attack|pure_defense|attack_cash}` 返回完整区间行与 `pnl` 供换仓区间 Tab；`/api/allweather/days/{date}?strategy=...` 返回对应日度持仓/归因/成交；
- **今日页**：`/api/today` 新增 `pure_attack`（`strategy` / `official` / `rebalance`），`/api/today/context` 新增 `pure_attack.segment`；盘中预估由 `CaptureIntradaySnapshot` 用同批行情/排名通过 `step_peer_day` 生成并写入 `pure_attack_preview` 快照（强制牛市决策、展示实际宏观），页面标注「强制牛市」与实际宏观状态，仅供进攻端对照；`pure_defense` / `attack_cash` 暂未进入盘中 snapshot/preview。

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
| 轮动节点 | 从 `CORE_ANCHOR` 起每 6 个交易日轮动（序号余 4） | 与调仓网格对齐 |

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
