# 份额拆分逻辑与策略执行说明

> 本文说明 Pentad 中“ETF 份额拆分”从客观事实到策略执行的完整链路。
> 当前本地规则版本：进攻排名 `core8-t1-v13`、防御排名 `defense-v6`、全天候 `allweather-v8`（生产尚未同步 v8）。
> 回测、参数邻域与冻结过程见 [`industry-split-consensus-study.md`](industry-split-consensus-study.md)；历史规则迭代见 [`theme-split-cluster-study.md`](theme-split-cluster-study.md)。

## 1. 总体分层

份额拆分不是单一因子，而是三层：

1. **客观事实层**：哪些 ETF 在哪天发生了份额拆分，以及滚动窗口内的客观统计；
2. **规则层**：
   - 规则一：单事件拆分风险（`split_risk`，进攻排名 + 全天候 `split_clean`）；
   - 规则二：行业过热 + 多经理拆分共识（`split_consensus`，全天候 v8 双重保护）；
3. **执行层**：
   - 进攻排名 `core8-t1-v13`：对候选打拆分风险扣分与市场级拆分因子；
   - 全天候 `allweather-v7/v8`：消费进攻排名，执行 `split_clean` 与 v8 目标权重保护；
   - 防御排名 `defense-v6`、防御目标：不参与拆分逻辑；
   - 今日/盘中预估：复用同一套事实与 `step_day` 纯引擎，只写 snapshot，不写正式表。

## 2. 客观事实层

### 2.1 `etf_share_scale`

原始份额跳变识别结果：

- `method='split' AND ratio>1`：份额拆分/折算放大，进入拆分事实与规则；
- `ratio<=1`：份额合并/折算缩小，仅作对照，不进入拆分信号；
- 时点：事件日 T 的拆分，信号日 D 只可使用 **`T < D`** 的事件，即 T+1 可用；
- 规则不直接相信“拆分”标签的含义，只把它当作可观测的供给方行为痕迹；热度、资格、共识、惩罚全部由策略层另行判断。

### 2.2 宏观拆分事实

- `fact_macro_split_daily`：按交易日记录拆分事件数、拆分 ETF 数、比例合计/最大值，以及滚动 20 个交易日口径（`split_event_count_20d`、`split_etf_count_20d`、`split_ratio_sum_20d`、`split_ratio_max_20d`）；
- `fact_macro_split_event`：逐事件记录日期、代码、名称、ratio、检测时间；
- 事实层只做统计，不做分类、热度、单公司批量、基金公司共识或熊市判断；由宏观重建/修复任务同步生成。

## 3. 规则一：单事件拆分风险（`split_risk`）

纯规则位于 `backend/app/finance/rankings/split_risk.py`，数据库适配位于 `split_risk_data.py`。

### 3.1 什么算有效拆分事件

对每个行业主题 ETF 拆分事件：

- **前期大涨/高位**（事件 ETF 自身价格）：
  - 不足 61 根日线不算；
  - 前 60 日涨幅 `r60 >= 20%`；或
  - 满足 250 根日线、距 250 日高点回撤 `dd250 >= -10%` 且 `r60 > 0`。
- **排除项**：
  - **熊市拆分**：`risk_condition=1` 时的事件不触发；
  - **单基金公司跨行业批量**：同一基金公司在滚动 20 个交易日内跨至少 2 个行业拆分，视为行政/运营批量，不触发；未知基金公司不按批量处理；
  - **未分类/other 行业**不触发。

### 3.2 命中范围与扣分

- **行业主题 ETF**：按 `etf_industry_exposure` 多行业暴露匹配；活跃行业中最大暴露达到 **0.30** 才命中，只取最大暴露行业，一只 ETF 只扣一次；
- **小宽基联动**：`category='broad'` 且 `board in star | chinext | star_chinext` 的宽基，若其关联行业命中拆分风险，固定扣 **0.20**；大宽基（沪深300/中证500/中证1000/A500 等无 board）不参与；
- **行业优先**：行业与宽基不叠加；
- **固定扣分**：进攻排名每命中一次扣 **0.20**；
- **生效窗口**：事件 T 的 T+1 起至 T+40 个交易日（约两个月）。

### 3.3 市场级拆分因子

进攻排名另行读取 `fact_macro_split_daily` 中**严格早于信号日**的最近一行，追加 `market_split_breadth_20d` 因子：

- 扣分 = `min(20日拆分ETF数 × 0.01, 0.10)`；
- 该值对当日全部候选相同，因此只改变总分与留痕记录，**不改变同日候选相对名次**；
- 真正有截面差异的扣分仍由 3.2 的行业/暴露事件惩罚承担。

## 4. 规则二：行业过热 + 多经理拆分共识（`split_consensus`，allweather-v8）

纯规则位于 `backend/app/finance/rankings/split_consensus.py`，数据库适配位于 `split_consensus_data.py`。这是 2026-12-20 冻结的增量规则，**不修改任何排名**，只进入全天候进攻目标权重。

### 4.1 信号定义（严格 T-1）

对每个行业，信号日 S 只使用 `A = S-1` 及之前的数据：

1. **行业过热**：
   - 行业主题 ETF 等权指数截至 A 的 `r60 >= 15%` 或 `r120 >= 25%`；
   - 行业活跃 ETF 数 ≥3（近 5 个交易日有行情，历史长度满足 120 日）。
2. **多经理拆分共识**：
   - 在滚动 60 个交易日窗口 `(A-60, A]` 内，该行业主题 ETF 发生 `method='split' AND ratio>1`；
   - 去重 ETF 数 ≥ **3**，去重基金公司数 ≥ **2**（基金公司由 ETF 名称后缀解析）；
   - 不要求单只 ETF 的年龄/净值/规模/换手资格，不要求“合格拆分占资格池比例”，也不设 top manager 上限；
   - 单一基金公司批量不满足多经理条件。
3. **触发与窗口**：
   - 首次满足 L2 条件的信号日开启 **20 个交易日**保护窗口；
   - 同一行业在 20 个交易日内再次满足，并入同一轮 episode；间隔超过 20 个交易日才算新一轮；
   - 研究中的 L1（≥2 只 ETF、≥2 家基金公司）只作为观察层，当前执行只认 L2；
   - v8 共识规则不再叠加宏观 `risk_condition` 过滤，过热条件本身作为前置约束。

### 4.2 目标权重双保护

仅在固定 5 日节点和 `split_clean` 构建**进攻目标**时，在既有 `overlay_exposure × theme_risk_multiplier` 缩放之后执行：

- **整体腿**：全部进攻目标权重 `× 0.80`；
- **行业腿**：目标组合中，对任一活跃行业暴露 `>= 0.30` 的 ETF，再 `× 0.75`；
- 两者同时命中时相乘（受影响 ETF 约 `0.80 × 0.75 = 0.60`），差额自动留作现金；
- 不改排名、不强制清仓、不增加换仓日；
- 防御目标、现金目标不受影响；
- 与 v5 `theme_risk_multiplier`（行业/主题份额增长 overlay）使用**独立字段**，不混用；现有 `theme_risk_multiplier` 仍按原规则生效。

### 4.3 字段与持久化

- `DayFacts` 携带：`split_consensus_active`、`split_consensus_industries`、`split_consensus_affected_codes`、`split_consensus_market_factor`、`split_consensus_industry_factor`；
- `DayResult` 与 `/api/allweather/days`、今日预估 payload 输出对应字段；
- `allweather_state_daily` 新增并迁移列：`split_consensus_active`、`split_consensus_industries`、`split_consensus_market_factor`、`split_consensus_industry_factor`；
- 批量全天候任务通过 `BatchFactsRepository` 预加载区间序列；单日/盘中预览按日回看加载；信号序列与回测 110 个活跃日完全一致。

## 5. 哪个策略执行哪一层

| 层级 | 规则 | 执行者 | 作用 |
|---|---|---|---|
| 规则一 | 单事件拆分风险 | 进攻排名 `core8-t1-v13` | 行业/宽基暴露命中扣 0.20；影响 TOP5 与前 15 缓冲带 |
| 规则一 | 市场级 20 日拆分因子 | 进攻排名 `core8-t1-v13` | 全员同值扣分，记录总分与因子，不改同日相对名次 |
| 规则一 | `split_clean` | 全天候 `allweather-v7/v8` | 有效拆分 T+1 若为进攻持有、非节点、非熊市且持仓命中，立即换仓并剔除命中代码，按正常缓冲带补足 |
| 规则二 | 行业过热 + 多经理共识双保护 | 全天候 `allweather-v8` | 固定节点/`split_clean` 进攻目标整体 ×0.80，命中行业暴露 ≥30% 再 ×0.75；不改排名、不清仓 |
| — | 防御 | 防御排名 `defense-v6` / 防御目标 | 不参与任何拆分规则 |

### 策略运行方式简述

- **进攻策略**不是独立运行的程序，而是全天候在 `state=attack` 时消费的排名组合：固定 5 日节点从进攻排名取 TOP5，已持有且排名在前 15 的保留；目标等权后按 `overlay_exposure × theme_risk_multiplier` 缩放，剩余现金；`split_clean` 和 v8 共识保护都在这个目标构建阶段生效。
- **防御策略**在 `state=defense` 时取防御排名 top3 + 国债 40/60 逆波动配置，完全不受拆分规则影响。
- **现金/空仓**状态不参与进攻目标缩放规则。
- 盘中预估复用相同事实装载与 `step_day`，只输出 snapshot，不写正式表；盘后结算才写入正式日度记录。

## 6. 为什么这么设计

- 份额拆分本身不是“利好”或“利空”，而是基金公司在净值高位改变交易单位、吸引申赎的行为；
- 多家独立基金公司在同一过热行业集中拆分，更像供给方的高位共识，而不是单一公司的行政操作；既可能对应行业相对走弱，也可能对应整体科技/主题 beta 见顶，因此 v8 用“行业腿 + 整体腿”双重保护，而不是只做行业剔除；
- 事实层只保留可观测行为，不做主观判断；规则层版本化、参数冻结；排名层与执行层分开，避免策略逻辑污染原始事实。

## 7. 边界

- 拆分因子不负责外生宏观/政策冲击。例如 2018 年贸易战回撤由宏观牛熊分界线、危险象限与防御切换处理，当年没有触发拆分共识信号；不应为了覆盖 2018 而反向拟合拆分规则。
- 规则一与规则二独立生效：规则一偏向“单事件立即反应 + 排名降权”，规则二偏向“行业共识形成后的短窗口仓位保险”；两者可以叠加，但字段与归因分开。
- 生产环境尚未同步 `allweather-v8`；生产仍为 `allweather-v7` 口径。本地库已按 v8 全量重建（终值 17.30935226）。

## 8. 代码位置

| 模块 | 职责 |
|---|---|
| `backend/app/finance/rankings/split_risk.py` | 规则一纯规则：热度、批量、熊市、宽基联动、惩罚 |
| `backend/app/finance/rankings/split_risk_data.py` | 规则一 SQLite 适配 |
| `backend/app/finance/rankings/split_consensus.py` | 规则二纯规则：过热阈值、L2 共识、episode 窗口、双保护因子 |
| `backend/app/finance/rankings/split_consensus_data.py` | 规则二 SQLite 适配：行业等权指数、拆分事件、窗口回看 |
| `backend/app/finance/rankings/scoring/core/score.py` | 进攻排名拆分扣分与市场级因子写入 |
| `backend/app/finance/allweather/engine/targets/attack.py` | 进攻目标权重与 v8 双保护因子应用 |
| `backend/app/finance/allweather/engine/targets/builder.py` | 固定节点/`split_clean` 目标构建分发 |
| `backend/app/finance/allweather/engine/step.py` | 状态机、`split_clean`、目标执行编排 |
| `backend/app/finance/allweather/data/facts.py` | 事实层拆分风险 / 共识因子装配 |
| `backend/app/finance/allweather/numpy_tasks/facts.py` | 区间批量预加载 |
| `backend/app/finance/allweather/runtime/preview/facts.py` | 盘中预估事实装配 |
| `backend/app/finance/allweather/data/store.py` | 状态表字段迁移与持久化 |
| `docs/industry-split-consensus-study.md` | v8 研究、回测与冻结过程 |
| `docs/allweather-rules.md` | 全天候引擎规则全文 |
