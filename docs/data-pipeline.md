# 数据链路设计：重建、每日增量、盘中快照与拼接

> 状态：设计稿。当前仓库已按此实现 `application/` 用例、`scheduler/` 薄调度和 `/api/ops` 手动入口。
>
> 一句话结论：**拉取分两条路，计算只有一套，落库分三种。**

---

## 1. 先校对当前理解

| 你的理解 | 判断 | 需要修正/补充的地方 |
|---|---|---|
| 事实数据有三类：ETF 原始数据、宏观数据、每日排名 | 基本正确 | 还有交易日历（时间轴）和全天候（事实的消费方）；ETF 原始数据也不是一张表，而是一组表 |
| 先拉全量 ETF 列表 | 正确 | 清单是全市场快照；要处理新增/退市/临时缺失，不能一次拉空就清库 |
| 按 ETF 编码重建全部原始数据 | 部分正确 | **日线、复权事件**可以按 ETF；**份额**是按日期拉全市场；**指数日线**按指数代码拉；不能统一说成“按 ETF” |
| 遍历 ETF 列表调用重建接口，就能重建全部数据 | 部分正确 | 日线可以这样；份额、指数、复权审计需要单独编排，不能只靠 ETF 日线接口 |
| 拉完 ETF 数据后计算 breadth60 | 基本正确 | 还需要沪深300 指数（MA250/风险状态）；MA60 需要 60 个交易日历史；要明确是“在上方占比”还是“在下方占比” |
| 宏观和每日排名没关系 | 部分正确 | **进攻排名**不读宏观；**防御排名**也不依赖宏观做打分，但依赖沪深300（下跌捕获/beta）；宏观和排名都是全天候的输入 |
| 每日排名 = 遍历交易日，取当天全部 ETF 的因子数据算分 | 正确但需补充 | 因子不是只看当天：需要 270 个交易日左右的历史窗口、份额 T-1、沪深300 基准、MACD 状态 |
| 重建流程：日历 → ETF → 宏观 → 排名，宏观和排名可并行 | 基本正确 | 完整顺序是：日历 → ETF 清单 → ETF 日线 → 指数 → 份额 → 复权 →（宏观 ∥ 进攻排名 ∥ 防御排名）→ 全天候；宏观和两条排名是兄弟关系，全天候是汇合点 |
| 每日拉取和全量重建不一样：按日期拉多个 ETF，而不是按 ETF 拉多日期 | 正确，这是核心区分 | 但要区分数据源能力：历史 K 线一次只能拉一个 ETF；实时行情才可以一次拉多个 ETF |
| 每 60 秒拉全量 ETF，同批写入宏观、排名与策略 preview | 正确 | 盘中结果只写 snapshot，不写正式事实；同一批行情统一供宏观、排名、preview 消费 |
| 宏观/排名的计算逻辑在重建和每日之间可以复用 | 完全正确 | 应把“拉取 / 计算 / 落库 / 编排”四层拆开，计算函数只接收“日期 + 该日可见的数据窗口” |
| 全天候还缺一个“拼接今日数据到持久库”的逻辑 | 正确 | 拼接 = 上一日状态 + 今日事实 → 今日记录，upsert 追加；不是重建，也不动历史 |

---

## 2. 事实分层

| 层 | 实体 | 粒度 | 主要表 |
|---|---|---|---|
| L0 | 交易日历 | 一天一行 | `trade_calendar` |
| L1 | ETF 原始数据 | 一只 ETF / 一天 / 一次事件 | `etfs`、`etf_daily`、`etf_shares`、`etf_share_scale`、`etf_adjust_event`、`etf_adjust_state` |
| L1 | 指数原始数据 | 一个指数 / 一天 | `indices`、`index_daily` |
| L2 | 宏观数据 | 一天一行（市场级） | `fact_macro_daily`、`fact_macro_breadth` |
| L4 | 每日排名 | 一天 × 一个策略 | `ranking_run`、`ranking_daily`、`ranking_detail_daily` |
| L5 | 全天候日度（后续） | 一天一行 | `allweather_*` |

这里的“宏观”不是 CPI/PMI，而是**市场状态**：

- `breadth60`：权益 ETF 中收盘价高于 MA60 的比例
- `hs300_below_ma250`：沪深300 是否在年线下方
- `risk_condition = breadth60 < 30% 且 hs300_below_ma250`

---

## 3. 三种运行模式

这是整个设计里最需要分清的部分。

### 3.1 全量重建（Rebuild）

**目标**：从零建库，或口径变更/数据修复后重算历史。

**粒度**：按 ETF 拉多日期（日线）；按日期拉全市场（份额）；按指数拉历史。

**优先走种子**：空库先把 `backend/seed/` 的 gzip CSV 还原成源数据表（ETF 清单、分类下拉元数据/板块关联/行业暴露、行情/份额/复权/份额跳变甄别、交易日历/指数、`app_meta`）；种子不包含宏观事实、拆分事实、每日排名、全天候日度等派生表。种子覆盖请求截止日时跳过联网拉取，由 NumPy 任务按宏观 → 排名 → 全天候全区间重建派生结果；种子未覆盖时先对截止日后做源数据增量再重建。种子缺失时才退回下面的全量在线链路。种子不包含 `today_*` / 盘中采样 / Ops 任务历史 / `etf_data_change`。

```text
交易日历
  → ETF 清单
  → ETF 日线（按 ETF：上市日 → 最近交易日）
  → 指数日线（按指数：全历史）
  → ETF 份额（按日期：全市场）
  → 复权/折算审计（按 ETF）
  → 宏观（按交易日逐日）
  → 每日排名（按交易日逐日）
  → （可选）全天候重建
```

宏观和两条排名可以并行；全天候必须等它们都完成。

特点：

- 慢，但可以断点续跑
- 所有写入幂等
- 主要用于首次建库、规则变更、数据修复
- **不需要每天跑**

### 3.2 每日正式增量（Daily Official）

**目标**：只补齐今天，不重算历史。

**粒度**：按日期拉当天多个 ETF 的数据。

```text
确定今天是不是交易日
  → 拉今天全市场 ETF 日线（逐只一天）
  → 拉今天指数收盘
  → 拉今天份额（T+1，可能为空）
  → 复权增量审计
  → compute_macro(today)
  → compute_attack_ranking(today)
  → compute_defense_ranking(today)
  → 全天候 append(today)
```

宏观和两条排名可以并行；全天候必须等三者都完成。

特点：

- 只写今天
- 依赖 watermark（上一已结算日）
- 失败可重试，不推进 watermark
- 不删除、不重算历史

### 3.3 盘中快照（Intraday Snapshot）

**目标**：交易时段内观察，不写正式事实。

**粒度**：批量实时行情，多只 ETF 一次请求。

```text
每 60 秒：
  抓取一批批量实时行情（全市场 ETF，多 ETF 并发）
  → 估算 breadth60 / 沪深300（quote_as_of）
  → 用同一批行情生成当日进攻/防御排名快照
  → 读上一官方全天候状态 + 同批行情
  → step_day(preview)
  → 写 fact_macro_intraday / today_snapshot（不写正式事实表）
```

特点：

- 高频、短缓存、可失败
- 盘中宏观是**估算**，不是正式事实
- 每轮只抓一批行情，宏观、排名与策略 preview 共享同一批价格；排名结果写 snapshot
- 只由调度器的盘中定时任务触发；今日页只读 `allweather_preview` / `pure_attack_preview` 快照，不在请求路径计算 preview，也不提供手动写 snapshot / patch 入口
- 不能把 snapshot 当成 official 数据使用

---

## 4. 数据源能力对照

这一节直接回答“能不能一次传多个 ETF / 一个日期”的问题。

| 数据 | 数据源 | 一次请求的粒度 | 支持日期范围 | 支持多代码 |
|---|---|---|---|---|
| ETF 清单 | 东财/天天基金（akshare） | 全市场快照 | 否 | 全量 |
| ETF 日线 | 腾讯/新浪 | **单只 ETF** | 是（腾讯约 650 根/次，需分块） | **否** |
| 实时行情 | 腾讯 `qt.gtimg.cn` | **多只 ETF** | 否（只有当前时点） | **是**（约 100 只/批） |
| ETF 份额 | 上交所/深交所 | **单日全市场** | 是 | 全市场 |
| 指数日线 | 中证指数 | 单指数 | 是（全历史） | 否 |
| 复权事件 | 源 qfq 与本地 qfq 比对推断 | 单只 ETF | 是 | 否 |

关键结论：

1. **历史日线**：一次一个 ETF，可以传日期区间，不能一次传多个 ETF。
2. **实时行情**：一次可以传多个 ETF，但只有当前时点，不能查历史。
3. **份额**：天然是“按日期、全市场”，不是“按 ETF”。
4. **指数**：单独一条链路，不要混在 ETF 日线里。

---

## 5. 公共计算层

### 5.1 原则

- **拉取（fetch）和计算（compute）分离**
- **计算和落库（store）分离**
- **重建 / 每日 / 盘中只决定“怎么装配输入、怎么写入”，不决定“怎么算”**

### 5.2 三个核心计算函数

#### `compute_macro(day, mode)`

- 输入：ETF 日线（最近 60 个交易日窗口）、沪深300 日线（最近 250 个交易日）、权益 ETF 标的池
- 输出：`breadth60`、`hs300_close`、`hs300_ma250`、`hs300_below_ma250`、`risk_condition`、涨跌家数
- 口径：
  - `breadth60 = 收盘 > MA60 的有效 ETF 数 / 有 MA60 的有效 ETF 数`
  - `risk_condition = breadth60 < 30% 且 hs300_close < hs300_ma250`
- `mode = official`：用今天收盘价
- `mode = intraday`：用前 59 个收盘 + 当前现价估算今天收盘

#### `compute_attack_ranking(day, mode)`

- 输入：ETF 日线（约 270 个交易日）、份额（严格 T-1）、沪深300 基准、MACD 状态
- 输出：分数、排名、因子明细
- **基础打分不读宏观**；行业拆分风险只读取 `fact_macro_daily.risk_condition` 做熊市过滤
- 候选池：A 股权益 ETF，规模/流动性达标
- 评分：6 因子固定权重 + 高位高波惩罚 + 拆分风险降权（v12）
- 行业拆分降权：`etf_share_scale(method='split', ratio>1)` 的拆分公司行业按 `etf_category.industry` 识别；
  进攻候选按 `etf_industry_exposure` 多行业暴露匹配（主行业仍用于展示/主题池，暴露可在页面/Agent 维护，权重合计 100%，阈值 0.30、取活跃行业最大暴露只扣一次）；
  仅当拆分前板块前期大涨（60 日涨幅 ≥20%，或 250 日高位附近且 60 日为正）、
  非单公司 20 日跨行业批量、非熊市拆分时，从 T+1 起 40 个交易日内对命中行业主题候选固定扣 0.20；
- 宽基联动降权：`etf_category.board`（`star` 科创板宽基 / `chinext` 创业板宽基 / `star_chinext` 双创宽基）
  按 `etf_board_industry_link`（首次由 `BOARD_LINKED_INDUSTRIES` 播种、管理页可维护）关联行业；仅 `category='broad'` 且带 `board` 的小宽基（科创/创业/双创）在任一关联行业处于拆分风险窗口时固定扣 0.20；
  行业主题/风格/其他 ETF 的 `board` 只作板块归属展示与筛选，不参与扣分；大宽基（沪深300/中证500/中证1000/A500 等）不联动；
  行业优先，行业与宽基不叠加；
  不改行业内部排序、不改原始数据、不改 `theme_share_growth20`，防御排名不生效

#### `compute_defense_ranking(day, mode)`

- 输入：ETF 日线（约 260 个交易日）、沪深300、成交额
- 输出：防御候选排名、`selected` 标记、目标权重
- **不依赖宏观做打分**：候选分数来自 ETF 与沪深300 的下跌捕获、beta、波动、回撤、流动性
- 宏观只用于展示风险上下文或全天候决策；如果页面需要 `risk` 标记，单独读宏观
- 当前代码 `defense.build_at` 会顺带读宏观来填充 `risk`/`breadth60` 返回字段，但排名行本身不使用；后续应把这段上下文与排名打分拆开
- 选出 top3 后：40% 动态权益（逆波动率）+ 60% 国债

### 5.3 重建 / 每日 / 盘中如何复用

三者调用同一套 `compute_*`，区别只在：

| 差异点 | 全量重建 | 每日正式 | 盘中快照 |
|---|---|---|---|
| 输入窗口 | 从库里读历史 | 从库里读历史 + 今天 | 库里历史 + 实时行情 |
| 模式 | official | official | intraday |
| 落库 | replace / upsert 历史 | upsert 当天 | snapshot，不写正式表 |

**不要为“重建”和“每日”各写一套评分逻辑。** 这是当前代码最容易混乱的地方，也是这次要拆开的核心。

---

## 6. 三种模式对照表

| 维度 | 全量重建 | 每日正式 | 盘中快照 |
|---|---|---|---|
| 触发方式 | 手动 / 口径变更 / 修复 | 收盘后 | 每 60 秒 |
| 日期范围 | 全部历史 | 今天 | 今天 |
| ETF 日线获取 | 单 ETF × 日期区间 | 单 ETF × 当天（或批量实时） | 批量实时行情 |
| 份额 | 按日期循环全市场 | 当天（T+1，可能为空） | 不需要 |
| 指数 | 全历史 | 当天收盘 | 实时/最近收盘 |
| 复权 | 全量审计/修复 | 增量审计 | 不需要 |
| 宏观 | 逐日重算 | 当天 | 盘中估算 |
| 排名 | 逐日重算 | 当天 | 最近排名 + 可选实时 |
| 落库 | 覆盖区间 | upsert 当天 | snapshot |
| 幂等 | 是 | 是 | 可重复 |
| 是否动历史 | 会 | 不会 | 不会 |

---

## 7. 拼接逻辑（Append / Upsert）

这是你提到“还欠缺”的部分，也是重建和每日之间真正的桥梁。

### 7.1 水位（Watermark）

每一类事实都应该记录一个“最后已结算日”：

- `trade_calendar`：最新日历日
- `etf_daily`：每只 ETF 的最新日期
- `etf_shares`：最新份额日期
- `fact_macro_daily`：最新宏观日
- `ranking_run`：各策略最新排名日
- `allweather_state_daily`：最新全天候日

每日增量只处理：

```text
watermark + 1 个交易日 → today
```

如果发现缺口，**不要跳过**：要么先补缺口，要么直接报错。

### 7.2 每日正式拼接顺序

```text
1. 校验 today 是交易日
2. 校验 previous = 上一交易日，且 previous 已经 settled
3. 写 L1：ETF 日线 / 指数 / 份额 / 复权
4. 计算并写 L2：宏观
5. 计算并写 L4：进攻排名、防御排名
6. 读上一日 allweather 状态
7. step_day(prev_state, today_facts) → today_result
8. upsert allweather_* 当天记录
9. 更新 watermark
```

### 7.3 幂等与重试

- 所有写入按主键 upsert；同一天重跑覆盖当天
- 每一步失败都不推进 watermark
- 重试从失败的那一步开始，不从头重算
- 只有显式 rebuild 才允许 replace 一个历史区间
- 拼接时如果发现前一日状态缺失或不连续，必须失败并转为补历史

### 7.4 拼接和重建的边界

| | 重建 | 拼接 |
|---|---|---|
| 前提 | 无 / 有起点 | 前一日状态必须存在且连续 |
| 范围 | 一段历史 | 只追加今天 |
| 是否重算历史 | 是 | 否 |
| 风险 | 慢、可能覆盖历史 | 水位错位、缺口未发现 |

---

## 8. 全天候的三种模式

完整规则见 [`allweather-rules.md`](allweather-rules.md)。

| 模式 | 输入 | 输出 | 是否写库 |
|---|---|---|---|
| 重建 | 全部历史事实 | 每日状态/持仓/盈亏/交易 | 是，覆盖区间 |
| 每日正式 | 上一日状态 + 今日事实 | 今日状态/持仓/盈亏/交易 | 是，upsert 当天 |
| 盘中预估 | 上一官方状态 + 盘中事实 | 今日预览 | 否，只返回 |

你提到的“拼接”就是**每日正式模式**的最后一步：拿上一日 checkpoint，算今天，追加今天。它不是重建。

---

## 9. 常见误区

1. **把“拉取”和“计算”混在一起**  
   拉取是 IO，计算是纯函数；混在一起会导致重建和每日各写一套逻辑。

2. **认为 ETF 日线和份额都是按 ETF 拉**  
   日线是按 ETF；份额是按日期、全市场。

3. **认为历史 K 线接口可以一次传多个 ETF**  
   腾讯历史 K 线一次一个 symbol；实时行情才是批量。

4. **认为实时行情能查历史日期**  
   实时行情只有当前时点；历史要走日线接口。

5. **认为宏观和排名完全无关**  
   进攻排名无关；防御排名也不依赖宏观打分，但依赖沪深300；宏观和排名都是全天候的输入。

6. **认为排名只看当天数据**  
   MA60、MA250、270 日动量都需要历史窗口。

7. **把盘中 snapshot 当正式事实**  
   盘中是估算，不能写进 official 表，也不能被正式排名/全天候当成已结算数据。

8. **把“拼接”当成普通 INSERT**  
   拼接需要 watermark + 前一日状态连续性校验 + upsert 幂等。

9. **每天全量重建**  
   日常只跑增量；重建只用于首次建库、口径变更、修复。

---

## 10. 定时任务与数据生成流图

### 10.1 哪些需要定时，哪些不需要

| 任务 | 是否定时 | 触发时机 | 说明 |
|---|---|---|---|
| ETF 清单刷新 | 是 | 每日 00:05 | 同步全量清单；新标的入库、长期缺席标的标记退市 |
| 新增 ETF 自动分类 | 是 | 每日 00:20 | 清单刷新后检查未分类在册 ETF；仅对目标新代码调用 Agent 并经校验写入分类/暴露 |
| 交易日历刷新 | 是 | 每日 00:10 | 独立任务，不承担业务逻辑 |
| 份额补全 | 是 | 交易日 T+1 的 00:10 | 独立任务，T+1 才发布；周五份额在周六 00:10 拉 |
| 盘中 snapshot | 是 | 交易日 09:15–15:05，每 60 秒 | 仅定时触发：抓一批实时行情 → 宏观 → 排名 → 策略 preview → 同批写入 snapshot |
| 盘后 official | 是 | 交易日 18:30（可选 22:30 重跑） | 仅收盘后数据 patch：最终行情 → 宏观 → 排名 → 全天候 append → official |
| 全量重建 | 否 | 手动 | 冷启动/修复，串联算子，不考虑定时 |
| 历史单日补全 | 否 | 手动 | 与盘后同一算子链，指定日期 |

核心原则：

- **日历和份额是独立定时任务**，不要塞进主数据流。
- **重建是手动冷启动**，只串联算子，不参与调度。
- **真正需要按时间驱动的是两条流图：盘中 snapshot 流和盘后 official 流。**
- 两条流图共用同一套计算函数，区别在输入质量和落库方式。

### 10.2 盘中 snapshot 流图

```text
ETF 实时行情（批量，同一批）
  → 盘中宏观估算
  → 盘中排名（同一批行情）
  → 全天候 preview + 纯进攻 preview（同一批行情）
  → snapshot 表（allweather_preview / pure_attack_preview，不写 official）
```

特点：

- 每 60 秒一次
- 用批量实时行情，不用历史 K 线接口
- 宏观/排名是估算
- 输出只用于今日页展示和操作提示

### 10.3 盘后 official 流图

```text
ETF 最终日线 / 指数
  → 复权审计
  → 宏观
  → 进攻排名 ∥ 防御排名
  → 全天候 append
  → official 表
```

特点：

- 交易日 18:30 触发
- 用最终收盘数据
- 宏观和两条排名可以并行
- 全天候读取上一日 checkpoint，append/upsert 今天
- 可选 22:30 再跑一次，覆盖晚到的数据

### 10.4 份额为什么是独立任务

份额是 T+1 发布，不能等它来跑当天的排名：

- 周五调仓使用的是**周四的份额**（严格 T-1）
- 周五的份额要等到**周六 00:10** 才拉取
- 因此份额任务独立于盘后 official 流
- 它的作用是保证下一个交易日的进攻排名有正确的 T-1 份额

### 10.5 定时器与依赖的关系

- 依赖关系是 DAG：ETF → 宏观 / 排名 → 全天候
- 定时器只是触发方式，不是依赖关系
- 不要把“几点跑”写进计算函数；计算函数只接收“日期 + 数据窗口”
- 日历/份额独立；盘中/盘后是两条流图；重建是手动编排

## 11. 推荐的模块划分

无论用 Python 还是 Spring Boot，建议按这四层拆：

```text
source/        数据源适配：分块、批量、重试、限流
compute/       纯计算：macro、attack ranking、defense ranking、allweather
repository/    upsert / replace / snapshot
orchestrator/  rebuild / daily / intraday / append
api/           只读查询
```

对应关系：

| 层 | 重建 | 每日 | 盘中 |
|---|---|---|---|
| source | 单 ETF 历史 / 按日期份额 | 单 ETF 当天 / 批量实时 | 批量实时 |
| compute | 同一套 | 同一套 | 同一套 |
| repository | replace 区间 | upsert 当天 | snapshot |
| orchestrator | 遍历历史 | watermark + 1 天 | 每 60 秒 |

---

## 12. 一句话记忆

> **拉取分两条路：重建按 ETF 拉历史，每日按日期拉当天。**  
> **计算只有一套：宏观、进攻排名、防御排名都复用。**  
> **落库分三种：重建覆盖、每日追加、盘中快照。**  
> **拼接 = 上一日状态 + 今日事实 → upsert 今天，不动历史。**  
> **定时只有两类独立任务（日历/份额）+ 两条流图（盘中 snapshot / 盘后 official）；重建是手动冷启动。**

---

## 13. ETF 原始数据变化与派生数据自动修复

### 13.1 三类原始变化

- **复权事件（price_adjust / price_full_repair）**：现金分红、拆分/合并、混合事件；
  原始 `raw_close` 不变，改写的是除权日前的 qfq 价格；复权修订号 `qfq_revision` 递增。
- **份额事件（share_scale / share_data）**：份额折算/拆分、真实申赎甄别、历史份额修订；
  `etf_share_scale` 记录 `split` / `flow`，份额修订号 `share_scale_revision` 递增。
- **分类/行业/宽基板块变化（category）**：代码库静态 CSV 只作为缺失数据的默认种子；网页分类清单/管理页
  与 Agent 应用通过 `classification_admin` 写入 `etf_category`、`etf_industry_exposure` 与四张元数据表。
  单只 ETF 关联/暴露变化、关联移除、板块关联行业变化会递增 `etf_category_revision` 并写
  `etf_data_change(source='category', repair_from='2015-01-01')`；仅修改下拉选项显示名称/说明/排序不递增版本。
  `sync_static_categories` 只为尚无分类/暴露的 ETF 补默认值，不覆盖已有编辑。行业仅对 `industry_theme` 有效，
  宽基板块作为板块归属覆盖 `broad/industry_theme/style/other`（`bond/cross_border` 不填），只有 `broad` 触发联动扣分。

每次可能改变历史口径的写入都会在 `etf_data_change` 记录一条待修复变化，至少包含
`source`、`code`、`change_date`（经济变化日）、`repair_from`（最早受影响派生日期）、
`detected_at` 与 `status`。`etf_data_change` 不写入预热种子，属于运行时审计日志。

### 13.2 patch 时自动检查与修复

- 盘后确认（18:30 / 22:30）：抓终值日线 → 指数 → 复权审计 → 检查待修复变化 → 若无待修复再跑当日宏观/排名/全天候。
- 夜间份额（00:10）：补份额 → 只扫描新发生日的份额跳变并甄别 `split` / `flow` → 若发现历史变化或自检发现口径问题则重算。
- 手工 patch/份额回补完成后同样走 `RepairDerivedData.refresh_pending`；静态分类清单同步在重建流程中执行，
  发现变化时记录待修复变化，由下一次盘后结算/夜间份额任务消费，避免盘中在请求线程里重算全历史。
- 修复顺序固定：宏观事实 →（必要时宏观广度）→ 受影响区间的每日排名 → 全天候连续重放（reset 区间）；
  三个计算步骤分别由第 14 节的独立 NumPy 任务执行，完成后刷新水位并写入 `derived_*` 版本标记。
- 若已有派生数据晚于修复终点，修复终点自动延伸到最新派生日期，绝不允许截断历史。

### 13.3 口径与不变量

- 收益、因子、排名、波动率统一使用同一 `qfq_revision` 的 `etf_daily.close`；真实价格、成交额、AUM 使用 `raw_close`。
- 份额类计算（排名资金因子、主题 20 日份额增长）先按 `etf_share_scale(method='split')` 把历史份额归一到最新口径；
  `flow` 是真实申赎，不参与折算；权重用原始份额 × 原始价格。
- 全天候只从受影响区间起点连续重放，区间之前必须存在连续 checkpoint；不允许只补中间某几天。
- 自检：`GET /api/ops/quality` 或 `python scripts/check_etf_data.py` 只读检查原始行情、复权事件、份额跳变、
  主题份额增长污染、派生版本一致性，并返回建议修复区间；`POST /api/ops/repair` 可消费待修复变化或修复指定区间。
- 份额拆分客观事实：`fact_macro_split_daily` 记录每日拆分事件数/不同 ETF 数/比例聚合及滚动20交易日口径
  （`split_etf_count_20d` 等）；`fact_macro_split_event` 记录逐事件明细。只读 `etf_share_scale(method='split', ratio>1)`，
  不含 flow、分类或策略判断；随宏观重建/修复写入，排名层按 T-1 可用读取最近一行，不重复回读原始 ETF 份额事件。

---

## 14. NumPy 独立计算任务

历史修复/区间重建不走逐日 SQL 循环，而是三个可单独调用的本地 NumPy 任务（不联网）：

| 任务 | 入口 | 输出 | 说明 |
|---|---|---|---|
| 宏观事实 | `finance/macro/numpy_task.py::run_macro_numpy` | `fact_macro_daily` + `fact_macro_split_daily` / `fact_macro_split_event` | 一次装配 close/指数矩阵，向量化滚动均值、广度、涨跌统计、10 日均值；主题份额增长复用拆分归一后的 `theme_flow`；拆分事实由 `etf_share_scale(method='split', ratio>1)` 聚合日度与滚动20交易日口径（客观事实，不含策略判断） |
| 每日排名 | `finance/rankings/numpy_tasks/run_rankings_numpy` | `ranking_run / ranking_daily / ranking_detail_daily` | 进攻 6 因子矩阵化 + 停牌/缺口标的精确窗口回退 + 拆分风险（行业暴露≥30% 扣 0.20 / 小宽基联动 0.20）预加载/固定扣分 + 读取 `fact_macro_split_daily` T-1 最近行的全市场20日拆分ETF市场级因子（`core8-t1-v13`，全市场同值扣 `min(数量×0.01,0.10)`，不改同日相对名次）；防御面板 + 逐日向量化 z 分/相关性选择；批量事务写三张表 |
| 全天候日度 | `finance/allweather/numpy_tasks/run_allweather_numpy` | 四张 `allweather_*` 表 + 四张 `strategy_*` 表 | `BatchFactsRepository` 一次预加载宏观/排名/防御明细/行情，按日调用同一个纯引擎 `step_day`，`save_results` 单事务批量落库；随后 `run_peer_range_numpy` 用强制牛/熊重建纯进攻和纯防守 |

```bash
cd backend
.venv/bin/python scripts/run_numpy_tasks.py --task macro --start 2020-04-20 --end 2026-12-18
.venv/bin/python scripts/run_numpy_tasks.py --task rankings --start 2020-04-20 --end 2026-12-18
.venv/bin/python scripts/run_numpy_tasks.py --task allweather --start 2020-04-20 --end 2026-12-18 --reset
```

- `MacroService.rebuild`、`RankingService.build_range`、`pipeline.run_allweather` 已委托到三个任务；
  `RepairDerivedData` 按“宏观事实 → 宏观广度 → 每日排名 NumPy 任务 → 全天候重建”顺序调用。
- 单日盘后/盘中仍复用原有单日入口（`build_day`、`run_day_if_stale`、快照），输出字段与批量任务一致。
- 进攻排名明细 `ranking_detail_daily` 同时保存 `split_risk_day`（当日生效/熊市清空行业与宽基、事件日期、生效窗口、剩余交易日）
  和逐候选 `split_risk`（active / bear_cleared / none、hit 与 would_be_hit、窗口和剩余天数）以及 `market_split` 事实；
  数据字典·每日排名页面据此展示当日因子面板、每行「拆分」状态列与展开明细，不改变评分。
- 等价性由 `tests/test_numpy_tasks.py`、`tests/test_split_risk.py` 与真实库场景脚本覆盖：宏观与旧 pandas 实现逐字段一致，
  排名分数/名次/状态/防御明细逐行一致（进攻明细仅浮点末位存在 1e-16 级差异）；行业拆分降权的单日与 NumPy 路径逐行一致。

---

## 15. 模块 Protocol 边界：读写拆分总表

finance 对外只有八个顶层门面文件 `app/finance/<pkg>_api.py`（`marketdata_api / classification_api / quality_api / macro_api / rankings_api / allweather_api / calendar_api / today_api`；子包内部不再有 api.py），
内部拆成 **Reader（只读查询，含不落库的实时计算）** 与 **Writer（写库/联网刷新/重建）** 两个 Protocol；
**不提供读写合并别名**（`MarketDataAPI`/`MacroAPI`/`RankingAPI`/`CalendarAPI`/`AllWeatherAPI`/`TodayAPI` 与
`get_*_api()/get_api()` 已删除，`app/finance/api.py` 兼容层文件亦删除），上层只能按用途声明 Reader 或 Writer。
建表 schema 归 `finance/data/schema.py`（与事实读取同属 data 层，不裸露在 finance 顶层）；
A 股权益股票池共享谓词（`is_equity_etf`/`load_etf_meta`）实体在 `finance/marketdata/universe.py`，经 `marketdata_api` re-export。
工厂统一为 `get_xxx_reader()` / `get_xxx_writer()`，同一模块的 Reader/Writer 是同一个进程内单例，
保证写入路径唯一（SOP §5）。`app/composition.py` 按“最窄 Protocol”装配各用例与本表。

| Protocol | 读/写 | 主要调用方 | 落库（或只读/联网不落库） |
|---|---|---|---|
| `CalendarReader` | 只读 | 今日页 calendar/status、settlement、rebuild、shares、字典日历路由、引擎区间编排 | 只读 `trade_calendar` |
| `CalendarWriter` | 写 | `RefreshCalendar`、`RebuildAllData` | 写 `trade_calendar`（00:10 定时 / 重建，唯一入口） |
| `MarketDataReader` | 只读 | 盘中快照用例（active_codes/quotes）、settlement/repair 的只读判定、today 采样（is_trading_time/quotes，联网但不落库） | 只读 `etfs / etf_daily / etf_data_change` 等；`quotes` 不落库 |
| `MarketDataWriter` | 写 | `RefreshEtfList / BackfillShares / ManageEtfClassification / SettleTradingDay / RebuildAllData / RepairDerivedData` | 写 L1 原始表、分类/元数据表、复权事件、`etf_data_change` 修复标记与派生版本 |
| `MacroReader` | 只读 | 宏观页读模型 | 只读 `fact_macro_daily` |
| `MacroWriter` | 写 | `SettleTradingDay / RebuildAllData / RepairDerivedData` | 写 `fact_macro_daily / breadth / split_daily / split_event`（NumPy 任务唯一入口） |
| `RankingReader` | 只读 | `today/view/settled`（因子明细）、今日排名 section（`annotate_rows`）、盘中快照（`build_intraday` 计算不落库） | 只读 `ranking_run / daily / detail_daily` |
| `RankingWriter` | 写 | `SettleTradingDay / RebuildAllData / RepairDerivedData` | 写 `ranking_run / ranking_daily / ranking_detail_daily` |
| `AllWeatherReader` | 只读 | 今日页 strategy/rebalance/records 读模型（`preview` 复用 `step_day` 但不写官方表） | 只读 `allweather_* / strategy_*` |
| `AllWeatherWriter` | 写 | `SettleTradingDay.run_day_if_stale / RebuildAllData / RepairDerivedData` | 写 `allweather_*` 四表 + `strategy_*` 四表（含伴生策略） |
| `TodayReader` | 只读 | 今日页各 section（快照读取、settled 兜底视图、盘中只读快照） | 只读 `today_snapshot / fact_macro_* / ranking_* / etf_daily`；绝不读盘中值混入 settled 视图 |
| `ClassificationReader`(classification) | 只读 | ETF 分类清单/暴露分页、元数据快照、Agent 范围快照、自动分类筛选、股票池谓词 `is_equity_etf` | 只读 `etf_category* / etf_industry_exposure / etf_*_option / etf_board_industry_link` |
| `ClassificationWriter`(classification) | 写 | `ManageEtfClassification` 与 Agent `apply_changes` 共用 | 写 `etf_category*` 元数据/板块联动 + 递增分类版本 + `etf_data_change` |
| `QualityReader`(quality) | 只读 | 派生修复链路、Ops 质量页 | 只读 `etf_data_change` + 自检 |
| `QualityWriter`(quality) | 写 | `RepairDerivedData`（标记 repaired/版本同步） | 写 `etf_data_change`（唯一读写域） |
| `TodayWriter` | 写 | 仅 `CaptureIntradaySnapshot`（60s 定时任务，经 TaskRunner） | 写 `fact_macro_intraday / today_snapshot`（快照唯一入口，无官方表写入） |

页面级聚合与补充边界（同轮新增，禁止再绕内部路径）：

| Protocol | 读/写 | 主要调用方 | 落库（或只读） |
|---|---|---|---|
| `EtfCatalogReader`(marketdata) | 只读 | ETF 详情页/清单覆盖分页/分类清单/暴露列表、Agent 范围快照与元数据、自动分类目标筛选 | 只读 `etfs/etf_daily/etf_shares/etf_share_scale/etf_category*/etf_industry_exposure/etf_data_change`；K 线纯函数（resample/MACD/state）由 `marketdata_api` re-export |
| `EtfFlowsReader`(marketdata) | 只读 | /flows 页全部只读接口（序列/日明细/区间统计/成本筹码/指数堆/水位） | 只读 `etf_flow_daily` |
| `EtfFlowsWriter`(marketdata) | 写 | 仅 `RefreshEtfFlows`（手动 TaskRunner） | 写 `etf_flow_daily` 唯一入口 |
| `MacroReader` 扩展 | 只读 | 宏观页（breadth 快照、区间序列、拆分日度/事件行、象限判定） | 只读 `fact_macro_* / index_daily` |
| `AllWeatherReader` 扩展 | 只读 | 字典 allweather 页（事实水位日）、records meta（历史修订号） | 只读 `allweather_* / fact_*` |
| `MarketDataReader` 扩展 | 只读 | Ops 质量页（`data_quality_report`） | 只读自检 |
| `MarketDataWriter` 扩展 | 写 | Agent 应用变更（`conn` 透传同一 repository 写入口） | 写 `etf_category*/etf_data_change` |

### 调用规范（唯一风格，`tests/test_module_boundaries.py` 机械守卫）

1. `app/api`、`app/application`、`app/scheduler` 只允许 import `app.finance.api` 与
   `app.finance.<pkg>_api`；纯函数/常量/DTO 一律经门面文件 re-export 后再被上层引用。
2. finance 工厂 `get_*_reader()/get_*_writer()` 只在 `app/composition.py` 调用：
   composition 装配 `Readers`（只读依赖集合，`app/application/queries/readers.py`）注入所有读模型
   （`TodaySections/TodayOverviewQueries/RecordsQueries/CategoryAgentService…`），并注入各 command 的 Writer。
   routes/scheduler 只调 `get_application()` 装配好的对象，不再现场取任何依赖。
3. `tests/` 对内部模块的白盒 import 采用冻结基线（只减不增）：被测模块自身的引擎/任务白盒测试保留，
   新代码不允许再引入新的内部路径。
4. 分类写路径唯一：网页 `ManageEtfClassification` 与 Agent `apply_changes` 共用
   `MarketDataWriter` 同一组 repository 写入口；读侧 Agent 范围快照经 `EtfCatalogReader`。

约束：

- 上层（`application/`、`api/routers/`、页面读模型）不再 import `finance/today/view|data|sampling` 内部路径，
  today 的对外能力全部收敛到 `today_api.py`（含 `PREVIEW_KIND` 等快照 kind 常量与伴生策略 preview kind）。
- 伴生策略常量 `PURE_ATTACK / PURE_DEFENSE / ATTACK_CASH / PEER_STRATEGIES` 由 `allweather_api.py` re-export。
- **schema 集中于 `app/finance/data/<domain>_schema.py`（八个文件，域内不放 schema.py）**，统一模板：
  docstring → 表名字典 `T_*` → SCHEMA（f-string，仅引用本域 `T_*`）→ 旧库列迁移 → `ensure_schema()` → `__all__`；
  `app/finance/data/__init__.py` 写明模板规范。store/仓储拼 SQL 必须 import 这些 `T_*` 常量，
  函数按 增/删/改/查 分区注释组织（macro store、allweather store、calendar repository、
  today store/repo、quality changes 已迁移）；
  存量裸表名由 `test_sql_raw_table_names_ratchet` 棘轮锁定（基线只减不增，按域分批迁移）。
- 读接口严格只读（SOP §5）：查询路径只持有 Reader；写只发生在结算/重建/盘中快照三条 TaskRunner 链路。
