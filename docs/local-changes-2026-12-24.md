# 本地未提交改动复原说明（截至 2026-12-24）

> 用途：本文档记录办公电脑上 Pentad 工作区里尚未提交的一批改动，供回家后在自己电脑上逐项复原。
> 本文只做说明与归档，**不包含生产业务代码修改**；生产环境仍停留在基线提交，等复原/验证后再决定发布。

## 0. 基线与总览

- 基线提交：`c6166bc fix(today): 换仓日盘中展示当前实际持仓与实时盈亏`
- 本地工作区相对基线的规模：**74 个已跟踪文件修改（约 950 insertions / 454 deletions）**，另有若干未跟踪实验文件。
- 主要改动分成 6 个功能主题 + 2 类临时代码：

| # | 主题 | 核心文件 | 是否需要重建数据 |
|---|---|---|---|
| 1 | S6.4.0 日历：6 日轮动 + 偶数日允许建仓/转攻 | `rankings/constants.py`、`rankings/scoring/core/rebalance.py`、`allweather/engine/calendar.py`、`decision.py`、`step.py` | 需要全量重建全天候及伴生策略 |
| 2 | 防御目标 100% 权益 ETF、去掉国债、关闭拆分共识行业腿、规则版本 `allweather-v11` | `core/contracts.py`、`rankings/defense.py`、`rankings/targets.py`、`allweather/engine/targets/defense.py`、`split_consensus.py` | 需要全量重建 |
| 3 | 新增伴生策略「牛攻熊空」`attack_cash`（后端引擎/存储/API/记录页） | `allweather/data/store.py`、`runtime/peers.py`、`engine/decision.py`、`engine/step.py`、`application/queries/records.py`、`frontend/src/features/records/*` | 需要重建伴生策略 |
| 4 | 宏观快照改用数据字典分类 + 首页「全量 ETF 水位」Tab | `finance/macro/snapshot.py`、`api/types/macro.ts`、`features/home/HomePage.tsx`、`EtfWaterTab.tsx`、`styles.css` | 不需要改表；读快照时实时按分类计算 |
| 5 | 今日页历史换仓卡文案修复 + 全站文案同步 | `today/components/RebalanceCard.tsx`、各 docs 文章、`CategoryConfigPanel.tsx` 等 | 不需要 |
| 6 | 实验性周期分析（未接入路由，tsc 会报错） | `finance/marketdata/cycles.py`、`features/cycles/*`、`scripts/analyze_cycle_*.py` | 不需要 |

建议复原顺序：**后端引擎 → API/查询 → 前端 → 文案/测试 → 重建数据 → 浏览器验收**。

> 注意：`README.md` 中把规则版本写成了 `allweather-v9`，实际代码是 `allweather-v11`。复原时以代码 `ALLWEATHER_RULE_VERSION = "allweather-v11"` 为准，建议顺手把 README 的 v9 改成 v11。

---

## 1. S6.4.0 日历：6 日轮动 + 偶数允许建仓/转攻

### 1.1 常量

文件：`backend/app/finance/rankings/constants.py`

```python
HOLD_TOP = 5
HOLD_BUFFER_RANK = 15
REBALANCE_EVERY = 6      # 交易日；S6.4.0 同状态轮动周期
REBALANCE_OFFSET = 4     # 序号除以 6 余 4 的交易日轮动（首个节点 2015-01-09）
ENTRY_EVERY = 2          # 偶数日允许首次建仓与防御转攻
ENTRY_OFFSET = 0
CORE_ANCHOR = "2015-01-05"  # 交易日序号锚点

ATTACK_RULE_VERSION = "core8-t1-v13"
DEFENSE_RULE_VERSION = "defense-v6"
```

`__all__` 新增 `REBALANCE_OFFSET` / `ENTRY_EVERY` / `ENTRY_OFFSET`。

### 1.2 节点算法

文件：`backend/app/finance/rankings/scoring/core/rebalance.py`

交易日序列从 `CORE_ANCHOR` 开始编号，设：

- `idx = calendar.index(day)`
- `start = bisect_left(calendar, anchor)`

判定与下一节点：

```python
# 轮动节点
should_rebalance(...):
    return (idx - start - offset) % step == 0

# 下一个节点（严格未来）
next_rebalance(...):
    rem = (idx - start - offset) % step
    nxt = idx + step - rem
    return calendar[nxt] if nxt < len(calendar) else None
```

- 轮动：`step=6, offset=4`。`2015-01-05` 的 `idx=start` 时 `(0-4)%6=2`，不是节点；第 5 个交易日（`idx-start=4`，`2015-01-09`）才是第一个轮动节点。
- 建仓/转攻：`step=2, offset=0`，即相对锚点的偶数序号日（`2015-01-05`、`2015-01-07`、`2015-01-09`…）。

文件：`backend/app/finance/allweather/engine/calendar.py`

- 新增通用 `_next_node(calendar, day, anchor, step, offset)`。
- `is_rebalance_node` / `next_rebalance_node` 增加 `offset=REBALANCE_OFFSET` 参数并改用新算法。
- 新增 `is_entry_node(...)`（默认 `step=ENTRY_EVERY, offset=ENTRY_OFFSET`）与 `next_entry_node(...)`。
- 注释由“固定五日网格”改为“6 日轮动 + 偶数建仓/转攻”。

### 1.3 状态机决策表

文件：`backend/app/finance/allweather/engine/decision.py`

函数签名：

```python
def decide_day(
    prev_state: EngineState,
    regime: str | None,
    is_due: bool,
    allow_entry: bool,
    *,
    bear_target: str = DEFENSE,
) -> Decision:
```

`is_due` 仅表示轮动节点；`allow_entry` 表示偶数允许建仓/转攻日。完整规则：

| 上一状态 | 宏观 | 条件 | 目标状态 | is_rebalance | reason |
|---|---|---|---|---|---|
| 任意 | 缺失 | - | 原状态 | False | `blocked_macro_missing` |
| `cash` | `bear` 且 `bear_target == CASH` | 任意 | `cash` | False | `bear_cash_hold` |
| `cash` | 任意（不满足上一行） | `not allow_entry` | `cash` | False | `initial_hold` |
| `cash` | `bull` | `allow_entry` | `attack` | True | `initial_buy` |
| `cash` | `bear`（`bear_target != CASH`） | `allow_entry` | `defense` | True | `initial_buy` |
| `attack` | `bear` 且 `bear_target == CASH` | 任意 | `cash` | True | `cash_enter` |
| `attack` | `bear`（默认） | 任意 | `defense` | True | `defense_enter` |
| `attack` | 非熊 | `is_due` | `attack` | True | `attack_rotate` |
| `attack` | 非熊 | `not is_due` | `attack` | False | `attack_hold` |
| `defense` | `bear` | `is_due` | `defense` | True | `defense_rebalance` |
| `defense` | `bear` | `not is_due` | `defense` | False | `defense_hold` |
| `defense` | 非熊 | `allow_entry` | `attack` | True | `defense_exit` |
| `defense` | 非熊 | `not allow_entry` | `defense` | False | `defense_hold_bull` |
| 未知 | 任意 | - | 原状态 | False | `blocked_unknown_state` |

关键点：

1. 牛转熊仍是**立即**切换（不看日历节点）。
2. 熊转牛不再等固定 5 日节点，而是等下一个**偶数允许日**（`allow_entry`）。
3. 同状态轮动（`attack_rotate` / `defense_rebalance`）只看 `is_due`（6 日轮动节点）。
4. `bear_target` 是新增参数：默认 `defense`（全天候），`attack_cash` 传 `cash`（详见第 3 节）。
5. 注意判断顺序：`cash` 状态先判断 `regime == BEAR and bear_target == CASH`，再判断 `allow_entry`，因此牛攻熊空在熊市即使碰到偶数日也继续空仓。

### 1.4 引擎接线与拆分清理

文件：`backend/app/finance/allweather/engine/step.py`

```python
def step_day(prev_state: EngineState, facts: DayFacts, *, bear_target: str = DEFENSE) -> DayResult:
```

`_decide_today` 中：

```python
is_due = is_rebalance_node(facts.calendar, facts.date)
allow_entry = is_entry_node(facts.calendar, facts.date)
decision = decide_day(prev_state, regime, is_due, allow_entry, bear_target=bear_target)
```

`split_clean` 逻辑不变：当 `decision.reason == "attack_hold"` 且当天是有效拆分 T+1、当前进攻持仓命中惩罚代码时，覆盖为 `Decision(ATTACK, True, "split_clean")`。后续 `attack` / `defense` 网格不会因临时切换移动。

### 1.5 今日页与配置接口

- `backend/app/application/queries/today/common.py`
  - `rebalance_calendar(today)` 返回值新增：
    - `is_entry_day: bool`
    - `next_entry_date: str | None`
    - `trading_days_to_entry: int | None`
  - 计算逻辑与轮动节点相同，基于 `is_entry_node` / `next_entry_node`；非交易日剩余交易日为 `None`。
- `backend/app/application/queries/today_rebalance.py`
  - `_rebalance_kind` 新增：`if reason in ("initial_buy", "defense_exit"): return "entry"`。
  - 注释/文档由固定节点改为轮动/建仓节点。
- `backend/app/application/queries/etf_category_config.py`
  - `category_config()` 增加返回：`rebalance_offset`、`entry_every`、`entry_offset`。
- `frontend/src/api/types/etf.ts`
  - `EtfCategoryConfig.rules` 增加 `rebalance_offset` / `entry_every` / `entry_offset`。
- `frontend/src/api/types/today.ts`
  - `TodayCalendar` 增加 `is_entry_day` / `next_entry_date` / `trading_days_to_entry`。
  - `TodayRebalanceKind` 增加 `'entry'`。
- 前端文案：
  - `frontend/src/features/today/components/RebalanceCard.tsx`
    - `KIND_LABEL`: `scheduled: '轮动调仓'`（原 `固定调仓`），新增 `entry: '建仓/转攻'`（cyan）。
    - `cardTitle` / `statusAlert` 中“今日调仓日”统一改为“今日轮动日”，模拟换仓提示改为“今日为轮动换仓日”。
  - `frontend/src/features/today/components/StrategyDecisionCard.tsx`
    - 增加 `nextEntry` / `entryRemaining` 展示：“下次允许建仓/转攻 …（还剩 N 个交易日）”。
    - `rhythmNote` 根据 `is_entry_day` 显示“今日为允许建仓/转攻日（偶数日），当前无需交易”。
    - 调仓节奏文案改为“每 6 个交易日轮动（序号余 4），偶数日允许建仓/转攻”。
  - `frontend/src/features/today/components/RankingsSection.tsx`
    - 调仓日/非调仓日提示改为轮动日/非轮动日，补充 `entryHint`：“今日为允许建仓/转攻的偶数日；”。
  - `frontend/src/features/etfs/CategoryConfigPanel.tsx`
    - 正常进攻换仓规则卡改为读取 `rules.rebalance_offset` / `rebalance_every`，文案“S6.4.0：每 6 个交易日轮动（序号余 4…），偶数日允许建仓与防御转攻”。

### 1.6 测试改动

- `backend/tests/test_allweather_schedule.py`：按 S6.4.0 重写日历/决策测试，`decide_day` 改为 4 个位置参数；覆盖 6 日轮动、偶数建仓/转攻、牛转熊立即、熊转牛等允许日。
- `backend/tests/test_allweather_theme_overlay.py`：测试日期改为合法网格日（如 `2015-01-09`）。
- `backend/tests/test_today_rebalance.py`：日期调整到新网格。
- `backend/tests/test_today_settled.py`：补交易日历并校验“进攻组合定期轮动”文案。

---

## 2. 防御目标 100% 权益 ETF、关闭拆分共识行业腿、版本 `allweather-v11`

### 2.1 防御权重与目标构建

- `backend/app/core/contracts.py`：

```python
EQUITY_WEIGHT = 1.0  # 本地实验口径：防御目标 100% 权益 ETF，不配置国债
TREASURY_CODE = "511010"  # 常量保留，但不再被防御目标使用
```

- `backend/app/finance/rankings/targets.py`
  - `weights_from_selection(codes, vols)`：逆波动率权重，总预算为 `EQUITY_WEIGHT`（现为 1.0），单只上限仍是权益预算的 50%（即 0.5），无法分配的部分留现金。
  - `target_from_ranking(ranking)`：只返回 `weights_from_selection(...)`；`selected` 为空时返回 `{}`（不再返回 `{TREASURY_CODE: 1.0}`），也不再补国债权重。
- `backend/app/finance/rankings/defense.py`
  - 文件头注释和 `note` 更新为“本地实验口径 100% 权益 ETF，单只上限 50%，剩余预算留作现金，不再配置国债”。
  - `_empty_build`：返回 `"cash_weight": 1.0`（原 `"treasury": {...}`）。
  - `build_at`：`cash_weight = round(1 - sum(p["weight"] for p in picks), 6)`，输出字段 `cash_weight` 替代 `treasury`。
  - 不再使用 `TREASURY_CODE` 生成防御组合。
- `backend/app/finance/allweather/engine/targets/defense.py`
  - 删除 `TREASURY_CODE` 导入。
  - `status in {"missing", "failed"}` → `Target({}, "defense_missing_cash")`。
  - 无 selected → `Target({}, "defense_empty_cash")`。
  - `target_from_ranking` 结果为空时也返回 `Target({}, "defense_empty_cash")`。
  - 正常时返回 `Target(weights, "ok")`。
- `backend/app/finance/allweather/engine/targets/builder.py`
  - `_DEFENSE_TARGET_STATUSES = {"ok", "defense_empty_cash", "defense_missing_cash"}`。
- `backend/app/finance/allweather/reasons.py`
  - `NOTE_TEXT`：`defense_empty_cash: "防御候选为空，防御组合保持现金"`、`defense_missing_cash: "防御明细缺失，防御组合保持现金"`（原 `defense_empty_treasury` / `defense_missing_treasury`）。
- `backend/app/application/queries/today_rebalance.py`
  - `_rebalance_kind` 现在也会把 `defense_exit` 归为 `entry`（见第 1.5 节）。

### 2.2 拆分共识保护：保留整体腿，关闭行业腿

文件：`backend/app/finance/rankings/split_consensus.py`

```python
SPLIT_CONSENSUS_INDUSTRY_FACTOR = 1.0  # 行业腿关闭（本地实验：去掉行业乘数）
SPLIT_CONSENSUS_MARKET_FACTOR = 0.80   # 全部进攻目标权重系数
```

- 整体腿仍为 `× 0.80`；命中行业暴露 ≥ 0.30 的 ETF 不再额外 `× 0.75`，实际只按 0.80 缩放。
- `backend/app/finance/allweather/engine/models/facts.py` 中 `split_consensus_industry_factor` 默认 1.0 的注释更新。
- `backend/app/finance/allweather/engine/targets/attack.py` / `builder.py` 注释由“固定节点”改为“日历调仓日或 `split_clean`”。
- 测试同步：`test_allweather_preview_parity.py`、`test_allweather_split_consensus.py` 断言行业因子为 1.0。

### 2.3 规则版本与影响

- `backend/app/finance/allweather/__init__.py`：

```python
ALLWEATHER_RULE_VERSION = "allweather-v11"
```

- 持久化结果读写时会校验 `rule_version`，所以回溯/记录页需要**全量重建**全天候及三个伴生策略后才能看到 v11 结果。
- 防御排名 `defense-v6` / 进攻排名 `core8-t1-v13` 版本未变；防御排名输出 JSON 的 `treasury` 字段改为 `cash_weight`，如需旧数据一致可重建防御排名或让读取端兼容；本次本地重建主要执行的是全天候全量重放（会同步重建伴生策略）。
- 本地验证基线：全天候 2911 个交易日（2015-01-05 → 2026-12-24），最新净值 `20.48469594`，状态 `defense`，`rule_version = allweather-v11`。

---

## 3. 新增伴生策略「牛攻熊空」`attack_cash`（本次重点）

### 3.1 策略定义（一句话）

> 使用**实际宏观**：牛市按全天候的进攻规则参与（6 日轮动 + 波动率 overlay + 主题乘数 + `split_clean` + 拆分共识整体腿）；宏观转熊当日收盘**立即清仓为现金**；熊市持有现金等待；转牛后在**偶数允许建仓日**重新进入进攻。全程不进入防御状态。

与已有伴生策略的区别：

| 策略 | 宏观 | 非熊市 | 熊市 |
|---|---|---|---|
| `pure_attack` | 强制牛市 | 始终进攻 | 不存在（强制牛） |
| `pure_defense` | 强制熊市 | 不存在 | 始终防御（100% 权益 ETF） |
| `attack_cash` | **实际宏观** | 牛/非熊：进攻 | 空仓现金 |

### 3.2 后端引擎

#### 3.2.1 决策与步骤

- `engine/decision.py`：`decide_day` 新增 `bear_target`（默认 `DEFENSE`）；`ATTACK + BEAR + bear_target == CASH` → `Decision(CASH, True, "cash_enter")`。
- `ATTACK + 非熊 + is_due` → `attack_rotate`；否则 `attack_hold`（继续保持原有 6 日轮动）。
- `CASH + BEAR + bear_target == CASH` → `bear_cash_hold`（即使当天是偶数日也继续持币）。
- `CASH + 非熊 + allow_entry` → `initial_buy` 进入 `ATTACK`；非偶数日 → `initial_hold`。
- `engine/step.py`：`step_day(..., bear_target=DEFENSE)` 将参数透传到 `_decide_today` → `decide_day`；其他因子/目标/执行完全复用，没有复制一套引擎。
- `engine/step.py` 的 `split_clean` 只会在 `attack_hold` 时触发，因此 `attack_cash` 进攻持有期间同样执行拆分清理。

#### 3.2.2 存储与运行时

- `backend/app/finance/allweather/data/store.py`

```python
PURE_ATTACK = "pure_attack"
PURE_DEFENSE = "pure_defense"
ATTACK_CASH = "attack_cash"
PEER_STRATEGIES: tuple[str, ...] = (PURE_ATTACK, PURE_DEFENSE, ATTACK_CASH)
```

- 复用原有四张表：`strategy_state_daily` / `strategy_position_daily` / `strategy_pnl_daily` / `strategy_trade_ledger`，以 `strategy` 列区分；`rule_version` 记录 `allweather-v11`；与全天候共享 `allweather_history_revision`，重建时会让记录页缓存失效。
- `backend/app/finance/allweather/runtime/peers.py`

```python
PEER_LABELS = {
    PURE_ATTACK: "纯进攻策略",
    PURE_DEFENSE: "纯防守策略",
    ATTACK_CASH: "牛攻熊空策略",
}

def step_peer_day(prev_state, facts, strategy):
    if strategy not in PEER_STRATEGIES:
        raise ValueError(f"unknown peer strategy: {strategy}")
    if strategy == ATTACK_CASH:
        result = step_day(prev_state, facts, bear_target=CASH)
        return result, result.state_after
    # pure_attack / pure_defense：强制宏观，展示时替换回实际宏观
    ...
```

- `run_peer_day_if_stale(conn, day)` 循环 `PEER_STRATEGIES`（现在是 3 个策略），每个策略校验断点连续性后调用 `step_peer_day` 并 `save_strategy_results`；缺少前一日断点且不是首日时抛 `AllWeatherDataError`，要求先全量重建。
- `prepare_peer_state` 同样支持 3 个策略。
- `backend/app/finance/allweather/numpy_tasks/peers.py`
  - `run_peer_range_numpy` 文档改为同时重建三个策略；`run_allweather_numpy` 在全量区间写入后自动调用它（`reset=True` 时会先清区间再重算）。
- `backend/app/finance/allweather/runtime/preview/runner.py`、`models.py`、`api.py`、`official.py`：
  - 类型/文档支持 `strategy` 传 `attack_cash`；
  - 但**盘中定时快照目前仍只为 `pure_attack` 生成 `pure_attack_preview`**，`pure_defense` / `attack_cash` 暂未进入盘前 snapshot/preview（`step_peer_day` 本身已支持，后续若要盘中对照可沿同一链路接入）。

#### 3.2.3 原因文案

`backend/app/finance/allweather/reasons.py` 新增/更新：

```python
"initial_hold": "未到允许建仓日（偶数日），保持现金",
"attack_rotate": "进攻组合定期轮动",
"attack_hold": "未到轮动日，继续持有",
"defense_hold_bull": "宏观转牛，等待允许转攻日退出防御",
"cash_enter": "宏观转熊，清仓保持现金",
"bear_cash_hold": "熊市空仓，等待转牛",
```

### 3.3 API 与读模型

- `backend/app/api/routers/dictionary/allweather.py`
  - `GET /api/allweather/days/{date}?strategy=attack_cash`：`day_detail` 文档明确支持 `pure_attack / pure_defense / attack_cash`，返回对应 `strategy_*` 表的持仓/PnL/成交，供记录页日度弹窗使用。
- `backend/app/api/routers/pages/records.py`
  - `GET /api/records/overview`：每条全天候行附带伴生策略同日净值；现在动态包括 `attack_cash_nav`。
  - `GET /api/records/strategies/{strategy}`：`strategy_overview` 接受 `attack_cash`，返回完整区间行（含 `pnl`），供换仓区间 Tab；非法策略返回 400。
- `backend/app/application/queries/records.py`
  - `_peer_nav_by_date` 改为按 `PEER_STRATEGIES` 动态生成 IN 占位符：
    ```python
    placeholders = ", ".join("?" for _ in PEER_STRATEGIES)
    rows = conn.execute(
        f"SELECT strategy, date, nav FROM strategy_state_daily "
        f"WHERE strategy IN ({placeholders}) AND date BETWEEN ? AND ?",
        (*PEER_STRATEGIES, start, end),
    )
    ```
  - `overview` 中每行按策略写入 `item[f"{strategy}_nav"]`（即 `pure_attack_nav` / `pure_defense_nav` / `attack_cash_nav`）。
  - 移除对 `PURE_ATTACK` / `PURE_DEFENSE` 的硬编码导入。
  - `strategy_overview` 仍校验 `strategy in PEER_STRATEGIES`。
- `backend/tests/test_peer_strategies.py`
  - 新增 `test_attack_cash_exits_to_cash_in_bear_and_reenters_in_bull_on_entry_day`：
    1. 2015-01-05 牛市 `initial_buy` → `attack`；
    2. 2015-01-06 转熊 → `cash_enter`（`is_rebalance=True`，持仓空，现金 1.0）；
    3. 2015-01-07 熊市 → `bear_cash_hold`；
    4. 2015-01-08 转牛但非偶数日 → `initial_hold` 继续空仓；
    5. 2015-01-09 偶数允许日 → `initial_buy` 重新进攻（持仓 C1-C5）。
  - records 断言增加 `attack_cash_nav` 与 `strategy_overview(ATTACK_CASH)`。
  - `test_pure_defense_forces_bear_even_in_actual_bull_macro` 更新：防御持仓只含 D1/D2，不含 511010，权重合计 1.0。

### 3.4 记录页「牛攻熊空」前端（逐文件说明）

#### 3.4.1 类型与 API

- `frontend/src/api/types/records.ts`
  ```ts
  export type RecordsStrategy = 'allweather' | 'pure_attack' | 'pure_defense' | 'attack_cash';

  export interface RecordsOverviewRow {
    ...
    pure_attack_nav?: number | null;
    pure_defense_nav?: number | null;
    attack_cash_nav?: number | null;
    pnl: RecordsPnlRow[];
  }
  ```
- `frontend/src/features/records/api.ts`
  - `fetchRecordsStrategy(strategy: Exclude<RecordsStrategy, 'allweather'>, start, end)` 不变，注释改为“伴生策略区间序列”，天然支持 `attack_cash`。
- `frontend/src/features/records/useRecords.ts`
  - `useRecordsStrategy(strategy | null, start, end)`：`enabled: Boolean(strategy)`，queryKey `['records','strategy', strategy, start, end]`，按需请求，不会默认加载三份策略明细。
- `frontend/src/features/records/recordsCache.ts`
  - `RECORDS_CACHE_VERSION` 从 **7 → 8**。原因是 overview 行新增 `attack_cash_nav`，旧 IndexedDB 缓存行缺字段；版本升级后浏览器自动丢弃旧缓存并重新拉取。若之前打开过页面仍看到缺数据，可点页面“清理缓存”或等版本失效逻辑生效。

#### 3.4.2 记录页主页面逻辑

文件：`frontend/src/features/records/RecordsPage.tsx`

1. 副标题改为：“全天候、纯进攻、纯防守、牛攻熊空四策略净值对比；换仓区间可切换策略 Tab，悬停查看 ETF 贡献，点击查看完整归因与成交。”
2. 曲线状态标签 `seriesStatus`：

```ts
if (key === 'attack_cash') return { text: '牛市进攻·熊市空仓', suffix: '', color: 'var(--pentad-up)' };
```

3. 按需加载牛攻熊空完整序列：

```ts
const attackCashStrategy = useRecordsStrategy(
  navVisibility.attack_cash || segmentStrategy === 'attack_cash' ? 'attack_cash' : null,
  start,
);
```

4. 区间 Tab 策略切换：

```ts
const activeSegmentStrategy =
  segmentStrategy === 'pure_attack'
    ? pureAttackStrategy
    : segmentStrategy === 'pure_defense'
      ? pureDefenseStrategy
      : segmentStrategy === 'attack_cash'
        ? attackCashStrategy
        : null;
const activeSegmentRows = useMemo(
  () => (segmentStrategy === 'allweather' ? rows : activeSegmentStrategy?.data?.rows ?? []),
  [segmentStrategy, rows, activeSegmentStrategy?.data],
);
```

5. 悬停卡里的持仓/贡献区（`strategyPnl`）：

```ts
if (navVisibility.attack_cash && attackCashStrategy.data) {
  map.attack_cash = toPnlMap(attackCashStrategy.data.rows);
}
```

并在 `useMemo` 依赖数组中加入 `navVisibility.attack_cash` / `attackCashStrategy.data`。

6. 下方 `RecordsSegmentsCard` 和 `RecordDayModal` 都传入 `strategy={segmentStrategy}`（即切到牛攻熊空 Tab 或日度弹窗时，数据源跟着切换到 `attack_cash`）。

#### 3.4.3 图表与指标

文件：`frontend/src/features/records/recordsChartOption.ts`

- 新增颜色 `ATTACK_CASH_COLOR = '#1677ff'`。
- 类型扩展：

```ts
export type NavSeriesKey = 'allweather' | 'pure_attack' | 'pure_defense' | 'attack_cash' | 'hs300';
export type RecordsStrategyPnlMaps = Partial<
  Record<'pure_attack' | 'pure_defense' | 'attack_cash', Record<string, RecordsPnlRow[]>>
>;
```

- 曲线开关选项：

```ts
export const NAV_SERIES_OPTIONS = [
  { key: 'allweather', label: '全天候', color: STRATEGY_COLOR },
  { key: 'pure_attack', label: '纯进攻', color: PURE_ATTACK_COLOR },
  { key: 'pure_defense', label: '纯防守', color: PURE_DEFENSE_COLOR },
  { key: 'attack_cash', label: '牛攻熊空', color: ATTACK_CASH_COLOR },
  { key: 'hs300', label: '沪深300', color: BENCHMARK_COLOR },
];
export const DEFAULT_NAV_SERIES_VISIBILITY = {
  allweather: true, pure_attack: false, pure_defense: false, attack_cash: false, hs300: false,
};
```

- 图表曲线构建：
  - 累计净值百分比序列 `attackCashPct = row.attack_cash_nav / firstAttackCashNav - 1`（`firstAttackCashNav` 取区间内第一个有效值），`connectNulls: false`。
  - 主净值线：`name: '牛攻熊空'`，`xAxisIndex: 1, yAxisIndex: 2`，实线 `width:2`，颜色 `#1677ff`。
  - 回撤线：`name: '牛攻熊空回撤'`，`xAxisIndex: 2, yAxisIndex: 3`，蓝色虚线 `width:1.2, type:'dashed'`，由 `attackCashDrawdown = pureDrawdown((row) => row.attack_cash_nav)` 计算。
  - 只有勾选 `visibleNavSeries.attack_cash` 时才渲染对应曲线。
- Tooltip：
  - 计算 `attackCashCumulative`（相对区间首个有效净值）与 `attackCashDaily`（相对上一行）；
  - 当勾选 `attack_cash` 时加入 `selectedSeries`（label `牛攻熊空`，蓝色）；
  - 当勾选且 `strategyPnl.attack_cash[row.date]` 存在时，在持仓区加入「牛攻熊空」区段（展示当日盘前持仓/涨跌/贡献），与全天候并列；
  - 在回撤区加入 `牛攻熊空回撤`（`drawdownAt(rows, index, item => item.attack_cash_nav)`）。

文件：`frontend/src/features/records/recordsMetrics.ts`

- `seriesValues` 增加：

```ts
case 'attack_cash':
  return rows.map((row) => (isValidValue(row.attack_cash_nav) ? row.attack_cash_nav : null));
```

- 指标口径（与其它曲线共用）：
  - 区间累计：`末值 / 首个有效值 - 1`；
  - 最大回撤：区间内相对历史峰值的最大跌幅（≤ 0）；
  - 夏普：日收益均值 ÷ 样本标准差 × √252（无风险利率按 0）；
  - 卡玛：区间年化收益 ÷ |最大回撤|；
  - 相对沪深300：本曲线区间累计 − 沪深300 区间累计；
  - 当前状态列显示 `seriesStatus` 的 `牛市进攻·熊市空仓`（颜色 `var(--pentad-up)`）。
- 因为 `computeVisibleNavMetrics` 遍历 `NAV_SERIES_OPTIONS`，勾选「牛攻熊空」后头部指标表会出现对应一行。

#### 3.4.4 换仓区间 Tab 与日度弹窗

- `frontend/src/features/records/RecordsSegmentsCard.tsx`
  ```ts
  const STRATEGY_TABS: Array<{ key: RecordsStrategy; label: string }> = [
    { key: 'allweather', label: '全天候策略' },
    { key: 'pure_attack', label: '纯进攻策略' },
    { key: 'pure_defense', label: '纯防守策略' },
    { key: 'attack_cash', label: '牛攻熊空策略' },
  ];
  ```
  切到「牛攻熊空策略」后，`RecordsPage` 将 `activeSegmentRows` 换成 `/api/records/strategies/attack_cash` 返回的行，区间表按该策略的换仓日重新聚合（包括 `cash_enter` 清仓日、`initial_buy` 建仓日、`attack_rotate` 轮动日、`split_clean` 等 `is_rebalance=1` 的日子）。
- `frontend/src/features/records/RecordDayModal.tsx`
  ```ts
  const STRATEGY_LABEL: Record<RecordsStrategy, string> = {
    allweather: '全天候策略',
    pure_attack: '纯进攻策略',
    pure_defense: '纯防守策略',
    attack_cash: '牛攻熊空策略',
  };
  const detail = useAllWeatherDay(date, strategy === 'allweather' ? undefined : strategy);
  ```
  弹窗标题显示“日期 · 牛攻熊空策略 · 状态”（`STATE_LABEL`：`attack` 进攻 / `defense` 防御 / `cash` 空仓）；底层请求 `/api/allweather/days/{date}?strategy=attack_cash`，显示该策略当日盘前持仓、收盘持仓、归因和成交。
- `frontend/src/features/records/api.ts` 注释更新为“伴生策略区间序列：供换仓区间 Tab 与日度弹窗使用”。

#### 3.4.5 本地重建结果与验收参考

本地库 `data/dailyscope.db` 全量重建到 `2026-12-24` 后：

| 策略 | 行数 | is_rebalance=1 | 截至 2026-12-24 净值 | 最新 state / reason |
|---|---:|---:|---:|---|
| allweather | 2911 | 568 | 20.48469594 | defense / defense_hold |
| pure_attack | 2911 | 490 | 12.14393604 | attack / attack_hold |
| pure_defense | 2911 | 486 | 2.50326641 | defense / defense_hold |
| attack_cash | 2911 | 527 | 20.34820025 | cash / bear_cash_hold |

`attack_cash` 全部原因分布（本地统计，可用于核对行为）：

| reason | 天数 | 其中 is_rebalance=1 |
|---|---:|---:|
| attack_hold | 1796 | 0 |
| bear_cash_hold | 531 | 0 |
| attack_rotate | 357 | 357 |
| initial_buy | 83 | 83 |
| cash_enter | 83 | 83 |
| initial_hold | 56 | 0 |
| split_clean | 4 | 4 |
| blocked_attack_ranking_empty | 1 | 0 |

状态天数：`attack` 2240 天、`cash` 671 天（从未进入 `defense`）。

记录页 3 年区间本地浏览器验证参考：牛攻熊空约 `+244.88%`、最大回撤约 `-11.49%`、夏普约 `1.99`、卡玛约 `4.67`、相对沪深300 约 `+227.49%`（具体随起止日/数据更新可能略有变化，以页面重算为准）。

浏览器验收要点：

1. 打开 `/records`，工具栏曲线开关出现 5 项：全天候、纯进攻、纯防守、牛攻熊空、沪深300；默认仅全天候打开。
2. 勾选「牛攻熊空」：出现蓝色累计净值曲线与蓝色虚线回撤曲线；头部指标表新增一行「牛攻熊空」，区间累计/最大回撤/夏普/卡玛/相对沪深300/当前状态齐全；悬停 tooltip 展示牛攻熊空累计、当日收益、当日盘前持仓与回撤。
3. 下方换仓区间切换「牛攻熊空策略」Tab：区间行来自 `attack_cash`；点某日打开日度弹窗，标题为“日期 · 牛攻熊空策略 · 状态”，空仓日为 `cash`，数据与 `strategy_state_daily` 对得上。
4. 首次加载旧缓存时，缓存版本 `8` 会自动使旧 IndexedDB 失效；必要时点“清理缓存”。

---

## 4. 宏观快照分类改造 + 首页「全量 ETF 水位」Tab

### 4.1 后端宏观快照

文件：`backend/app/finance/macro/snapshot.py`

旧逻辑：`themes.theme_of` 推算主题 + 硬编码 `_BROAD` / `_GROUPS` 分组，输出 `theme` / `group`，`themes` 按 `group` 汇总。

新逻辑：

1. `_classification_lookup(conn)`：读取数据库字典表
   - `etf_category_option`（`value, label` 覆盖一级分类标签）
   - `etf_industry_option`（`value, label` 覆盖行业标签）
   - `etf_category`（`code, category, industry` 映射每只 ETF 的分类归属）
   - 任一张表不存在/读取失败时退回 `app.finance.marketdata.categories` 的 `CATEGORY_LABELS / INDUSTRY_LABELS / INDUSTRY_THEME / INDUSTRY_OTHER` 默认常量（不抛异常）。
2. `_classification_for(code, ...)` 返回：

```json
{
  "category": "industry_theme",
  "category_label": "行业主题",
  "industry": "semiconductor",
  "industry_label": "半导体",
  "industry_group": "半导体"
}
```

   - 非行业主题 ETF 的 `industry` / `industry_label` 为 `null`，`industry_group` 取 `category_label`；
   - 行业主题 ETF 的 `industry_group` 取 `industry_label`，缺行业时归 `other` 标签。
3. `build_snapshot` / `load_snapshot`
   - ETF 行写入上述分类字段；
   - 兼容保留旧字段：`theme = industry_group`、`group = category_label`；
   - `load_snapshot` 不再使用旧 `group_name` / `theme`，每次读取时按当前数据字典实时重算分类；因此分类调整后无需重建事实表（内存缓存 `DB_PATH:as_of` 到期或重启进程后生效）。
4. `_group_summary(etfs, field)` 按指定字段汇总 valid/above/ratio/median_deviation/median_ret5，并按 `(-valid, theme)` 排序。
5. `_summarize` 输出：
   - `themes`：按 `category_label` 汇总（原 `group` 语义）；
   - 新增 `industry_themes`：按 `industry_group` 汇总（行业分类视角）。
6. `backend/app/api/routers/dictionary/macro.py`
   - `_snapshot` fallback 空快照新增 `"industry_themes": []`。

> 后端 `/api/macro/overview` 接口本身已存在，返回 `{as_of, macro, history, breadth}`；本次只是给 `breadth` 增加分类字段和 `industry_themes`。

### 4.2 前端类型与数据 Hook

- `frontend/src/api/types/macro.ts`
  - 新增 `MacroOverviewMacro`、`MacroOverview`；
  - `MacroBreadthEtf`：移除旧 `theme` / `group` 声明，增加 `category / category_label / industry / industry_label / industry_group`；
  - `MacroBreadthSnapshot` 增加 `industry_themes: MacroBreadthTheme[]`，`themes` 注释改为“按一级分类汇总”。
- `frontend/src/api/client.ts`：新增 `fetchMacroOverview = () => getJson<MacroOverview>('/api/macro/overview', HEAVY_TIMEOUT_MS)`。
- `frontend/src/features/macro/useMacroDaily.ts`：新增 `useMacroOverview()`（queryKey `['macro','overview']`，staleTime 60 秒）。

### 4.3 首页「全量 ETF 水位」Tab

- `frontend/src/features/home/HomePage.tsx`
  - 原首页主体抽成 `HomeOverview()`；`HomePage()` 改为 antd `Tabs`：
    - `overview` → `核心框架`（原首页内容）；
    - `water` → `全量 ETF 水位`（`<EtfWaterTab />`）。
  - Tab 状态写入 URL query：`/?tab=water`（`useSearchParams`），刷新/分享可保持。
  - 首页增加按钮「查看全量 ETF 水位」跳转 `/?tab=water`。
  - 防御策略卡片文案改为“逆波动率分散配置；防御期 100% 权益 ETF，不再配置国债”。
  - 执行节奏说明改为“每 6 个交易日轮动，偶数日允许建仓/转攻”。
- 新增 `frontend/src/features/home/EtfWaterTab.tsx`（未跟踪，约 466 行）
  - 数据源：`useMacroOverview()` 的 `breadth`；只读，无写操作。
  - 顶部概览卡：水上/全部、水下、breadth60、中位偏离等统计；展示 `as_of`、`macro` 摘要。
  - 交互：
    - 水位切换 `Segmented`：水上 / 水下 / 全部；
    - 分组维度 `Segmented`：一级分类（`category_label`） / 行业分类（`industry_group`）；
    - 分组筛选 `Select` + 名称/代码关键词 `Input`；
    - 分组 chips：按 `themes`（一级分类）或 `industry_themes`（行业分类）展示各组水上只数与占比，点击可筛选。
  - 颜色：
    - `waterColor(row, dark)` / `waterTextColor(row, dark)`：按 `deviation`（相对 MA60 偏离）归一化到 `0..1`（`Math.min(1, Math.abs(deviation) / 0.12)`），水上用红色系、水下用绿色系，深色模式有独立底色；
    - `themeChipColor(theme)`：全水下绿色、全水上红色、水上占比 ≥50% 红色，否则默认。
  - 明细卡片：每只 ETF 显示现价、MA60、偏离幅度、5 日收益等，按分类卡片滚动区展示；`water-scroll` 最大高度 720px、移动端 70vh；卡片 hover 轻微上浮。
- `frontend/src/styles.css`：新增 `.water-scroll`、`.water-card`、移动端媒体查询样式。

---

## 5. 今日页历史换仓卡文案修复（本轮截图问题）

### 5.1 问题

在 `/dictionary/today` 页面上，左侧「当前持仓」展示的是最新正式日（例如 2026-12-24）的持仓与当日涨跌；右侧「最近一次换仓 · 2026-12-22」展示的是 2026-12-22 换仓日的持仓与当天涨跌/贡献。两者日期不同，数据本身一致，但历史换仓卡标题旁显示“当日未调仓”、底部只写“当日涨跌与贡献为换仓日当天行情，不代表今日实时涨跌”，容易被读成与当天数据矛盾。

### 5.2 修复

文件：`frontend/src/features/today/components/RebalanceCard.tsx`

`verdictTag` 增加 `historical` 参数，并传入 `isHistoricalOfficial`（`mode === 'latest_official' && !is_today`）：

```tsx
function verdictTag(strategy?: TodayStrategySection, historical = false) {
  ...
  // 标题显示历史换仓日时，“当日未调仓”指的是今天，避免与卡片日期混淆。
  const todayOnly = historical && strategy.mode === 'official';
  const title = todayOnly ? verdict.title.replace('当日', '今日') : verdict.title;
  const detailText =
    todayOnly && strategy.data.date
      ? `今日 ${strategy.data.date}：${verdict.detail}`
      : verdict.detail;
  ...
}
```

调用处：

```tsx
{verdictTag(strategy, isHistoricalOfficial)}
```

底部脚注改为：

```tsx
: isHistoricalOfficial
  ? `正式换仓记录${data.date ? `（${data.date}）` : ''}；表中涨跌与贡献均为${data.date ?? '换仓日'}当天行情，不是今日${strategy?.data?.date ? `（${strategy.data.date}）` : ''}的当日涨跌，今日涨跌见左侧当前持仓。`
  : `正式换仓记录${data.date ? `（${data.date}）` : ''}。`
```

验收时在浏览器看到：

- 标题：`最近一次换仓 · 2026-12-22` + `今日未调仓` 标签 + `已落库` + `轮动调仓`；
- 脚注明确“表中涨跌与贡献均为 2026-12-22 当天行情，不是今日（2026-12-24）的当日涨跌，今日涨跌见左侧当前持仓”。

---

## 6. 配套文案与文档更新

这些文件大多是规则/版本文案同步，不改变逻辑，但与代码一起提交才能避免页面与文档口径不一致：

- `CLAUDE.md`
  - 记录页四/五曲线开关说明更新为“全天候 / 纯进攻 / 纯防守 / 牛攻熊空 / 沪深300”；
  - overview 行字段补充 `attack_cash_nav`；
  - 伴生策略按需加载说明改为 `pure_attack/pure_defense/attack_cash`。
- `README.md`
  - 记录页五条曲线、四策略 Tab、牛攻熊空规则说明；
  - S6.4.0 日历、防御 100% 权益 ETF、伴生策略从两个变三个；
  - 注意文中仍写 `allweather-v9`，与代码 `allweather-v11` 不一致（复原时建议统一）。
- `docs/allweather-rules.md`
  - 调仓日章节重写为 6 日轮动 + 偶数建仓/转攻节点；
  - 决策表、进攻/防御目标、overlay 执行频率、拆分共识保护、防御 100% 权益 ETF、伴生策略（新增牛攻熊空）、派生指标周期名 `rotation6` 等全部同步；
  - 规则版本 `allweather-v11`。
- `docs/data-pipeline.md`
  - 防御 top3 配置说明改为 100% 权益 ETF、单只上限 50%、剩余现金、不再配置国债。
- `docs/share-split-rules.md`
  - 版本号与行业腿关闭说明；全天候规则版本改为 `allweather-v11`。
- 前端文档文章（`frontend/src/features/docs/articles/`）：
  - `AllweatherEngine.tsx`：固定 5 日节点 → 每 6 个交易日轮动 + 偶数日建仓/转攻；防御 40/60 → 100% 权益 ETF；例子改为“某个轮动节点”；
  - `AttackFactors.tsx`：调仓网格文案；`split_clean` 不再提固定 5 日节点；
  - `DefenseFactors.tsx`：去掉“40% 权益 + 60% 国债”，改为 top3 逆波动率 100% 权益 ETF、单只上限 50%、不足现金；国债不再进入组合；
  - `LessonZhiqin.tsx` / `MacroQuadrant.tsx` / `MarketLessonsOverview.tsx` / `StrategyOverview.tsx`：固定节点改为 S6.4.0/偶数允许日，调仓节奏改为 6 日轮动，防御权重说明同步；
  - `AllWeatherPage.tsx`：降级提示“100% 国债”改为“保持现金”；
  - `RankingsSection.tsx` / `StrategyDecisionCard.tsx` / `RebalanceCard.tsx`：见第 1.5 与第 5 节；
  - `CategoryConfigPanel.tsx`：规则卡读取新日历字段。
- `backend/app/api/routers/pages/records.py`、`backend/app/api/routers/dictionary/allweather.py`、`backend/app/finance/allweather/{api.py,runtime/official.py,runtime/preview/models.py,runtime/preview/runner.py,numpy_tasks/peers.py}`：docstring 同步支持 `attack_cash` / 伴生策略说法。
- `backend/app/finance/allweather/engine/models/facts.py`、`engine/regime.py`、`engine/sizing.py`、`engine/targets/attack.py`：注释由“固定节点”改为“日历调仓日”等。

---

## 7. 实验性周期分析（未接入路由，可选）

这批文件是本地新的多周期拟合探索，**目前前端没有接入路由，且缺少类型/接口定义，直接全量 `tsc` 会报 12 个错误**；复原主干功能时可以先不带，等完善后再纳入。

### 7.1 后端纯函数与脚本

- `backend/app/finance/marketdata/cycles.py`（未跟踪，约 260 行）
  - 对升序日 K 的对数收盘价做“线性趋势 + 多正弦周期”拟合；
  - 参数：`DEFAULT_SINCE="2015-01-01"`、`DEFAULT_PROJECTION=60`、`MIN_BARS=180`、`CYCLE_COUNT=8`、`MIN_PERIOD=4`、`MIN_SEPARATION=1.25`、`MAX_PERIOD_DIVISOR=1.8`；
  - 贪心选周期（残差上逐个找最优周期 + 邻域细化 + 联合最小二乘）；输出每个周期的周期长度、振幅、强度、阶段（rising_early/rising_late/falling_early/falling_late）、距峰/谷天数、历史拟合序列、机械外推 `projection` 和 notes；
  - 纯计算，不读写数据库。
- `backend/tests/test_cycle_analysis.py`：合成正弦恢复 3 个周期、阶段/外推校验、短历史降级。
- `backend/scripts/analyze_cycle_weekly.py`：
  - 用历史全天候持仓做周度样本，只用 T 及以前数据拟合，预测下一周方向，统计命中率/置信度校准；只读数据库，输出 CSV/JSON（用 `argparse` 参数控制，`--help` 查看）。
- `backend/scripts/analyze_cycle_divergence.py`：
  - 只拟合 T-20 之前的数据，外推最近 20 日与真实 K 线比较，统计方向一致率、末端背离、RMSE 等。
- `backend/scripts/analyze_cycle_top5_nextday.py`：
  - 每周四进攻 TOP5 样本，截断到周四收盘，预测下一交易日；统计方向命中、收益误差、置信度分层与周期增量。
- 这些脚本都只读数据库、不写业务表，带进程数/输出路径参数，复用环境变量限制 BLAS 线程。

### 7.2 前端实验页

- `frontend/src/features/cycles/CyclesPage.tsx`（378 行）、`cycleOption.ts`（241 行）、`useCycles.ts`（11 行），均为未跟踪文件。
- 当前缺失：
  - `@/api/types` 里没有 `CycleComponent` / `CycleStage` 类型；
  - `@/api/client` 里没有 `fetchCycleAnalysis`；
  - `app/routes.tsx` 未注册 `/cycles` 页面；
  - 因此 `npm run build` / `npx tsc --noEmit` 会在 `features/cycles` 报 12 个类型错误（不影响其它页面编译：过滤掉 `features/cycles` 后 tsc 通过）。
- 若后续继续做，需要在后端增加 `/api/.../cycles/{code}` 路由（调用 `cycles.analyze_bars`）、补前端 API/类型、在 routes/docs 入口挂载。

---

## 8. 本地杂项（不随代码提交）

- `.qoder/`（未跟踪）：本地技能 `market-lessons`、`seed`、`verify` 等配置；
- `AGENTS.md`（未跟踪）：AI 协作说明；
- `data/`（未跟踪，DB 已被忽略规则排除）：本地 SQLite 数据快照，**绝不提交到 Gitee**。
这些不属于业务代码复原内容；如果自己电脑上需要同样的 AI 技能，可单独复制 `.qoder/`、`AGENTS.md`，但不要带入生产服务。

---

## 9. 复原步骤与验证清单

### 9.1 应用代码

从基线 `c6166bc` 开始，按第 1–6 节逐文件修改；或直接基于办公电脑上当前工作区的完整 `git diff` 导出补丁（办公电脑上已导出 `/tmp/pentad_local.diff`，3601 行，包含全部已跟踪文件改动；未跟踪新增文件需按本文第 3/4/7 节单独复制/重建）。修改完成后建议检查：

```bash
cd backend
.venv/bin/ruff check .
.venv/bin/python -m pytest -q
# 本地当前结果：ruff 全通过；152 passed
```

前端：

```bash
cd frontend
npm run lint
# 本地结果：0 errors，6 个既存 routes.tsx react-refresh warnings
npx tsc --noEmit
# 注意：当前工作区含未完成 features/cycles/*，会报 12 个错误；
# 过滤 features/cycles 后无错误。若不恢复 cycles 实验文件，则 full tsc 通过。
```

### 9.2 重建数据（重要）

因为日历网格、防御目标权重、规则版本均改变，旧结果（`allweather-v8` / 旧 5 日网格）不能沿用。全量重建全天候后，`run_allweather_numpy` 会自动同步重建三个伴生策略（含 `attack_cash`）：

```bash
cd backend
# 方式 A：命令行（自动读 PENTAD_HOME 或 --db；--end 省略时取 etf_daily 最新交易日）
.venv/bin/python scripts/run_numpy_tasks.py \
  --task allweather --start 2015-01-05 --end 2026-12-24 --reset
```

或方式 B：在 Ops 页面 / `POST /api/ops/rebuild` 提交重建，设置 `reset_allweather=true`（`use_seed=true` 默认即可；如分类/排名也需要重算，可将 `rankings=true, macro=true` 一并执行）。

重建完成校验（本地 SQLite）：

```sql
-- 全天候最新
SELECT date, nav, state, reason, rule_version
FROM allweather_state_daily ORDER BY date DESC LIMIT 1;

-- 伴生策略行数与最新净值
SELECT strategy, COUNT(*), SUM(is_rebalance), MAX(date), MAX(rule_version)
FROM strategy_state_daily GROUP BY strategy;

SELECT strategy, date, nav, state, reason
FROM strategy_state_daily
WHERE strategy IN ('pure_attack','pure_defense','attack_cash')
ORDER BY strategy, date DESC;
```

本次本地重建后参考值：全 2911 日、至 `2026-12-24`；allweather `20.48469594`；`pure_attack 12.14393604`；`pure_defense 2.50326641`；`attack_cash 20.34820025`（cash / bear_cash_hold）；`strategy_state_daily` 三个策略均为 2911 行且 `rule_version=allweather-v11`。

### 9.3 启动与浏览器验收

```bash
# 后端（不需要定时器避免干扰本地调试）
cd backend && PENTAD_ENABLE_SCHEDULER=0 .venv/bin/python -m uvicorn app.main:app --port 8003

# 前端
cd frontend && npm run dev   # 5177，/api 代理到 127.0.0.1:8003
```

检查：

1. `/records`：五条曲线开关、牛攻熊空蓝色净值/回撤、指标行、悬停持仓、区间 Tab「牛攻熊空策略」、点击日度弹窗（含空仓日）；
2. `/dictionary/today`：历史换仓卡显示“最近一次换仓 · 日期 / 今日未调仓”，脚注日期明确；新建仓/转攻日显示「建仓/转攻」标签；
3. `/` 首页：Tab「核心框架 / 全量 ETF 水位」切换；`/?tab=water` 直达；水位切换、一级/行业分类切换、搜索与分组筛选；桌面与移动端宽度检查布局和滚动区；
4. `/dictionary/etfs` 分类配置页：规则卡展示“每 6 个交易日轮动（序号余 4…），偶数日允许建仓与防御转攻”；
5. 文档文章 `/docs` 里的规则文案是否与当前代码一致。

### 9.4 缓存与发布提醒

- 记录页 IndexedDB 版本已升至 `8`，首次打开会自动拉取新 overview（含 `attack_cash_nav`）；如有旧数据残留，可点“清理缓存”。
- 生产环境目前未改动业务代码；后续发布时注意 `ALLWEATHER_RULE_VERSION` 为 `allweather-v11`，服务启动/读取旧结果时可能触发规则版本校验失败，需先完成重建或按发布流程处理。

---

## 10. 补充分析：2018-10-18 红色熊市背景为何有仓位、35% 阈值从哪来

> 本节为 2026-12-24 追加的排查记录，用于回答记录页截图中的疑问：  
> `2018-10-18` 弹窗显示「防御 / 危险/熊市」，但全天候有 50% 银行 ETF 仓位、牛攻熊空还有 5 只进攻 ETF 仓位。  
> 结论分为两部分：全天候的 50% 防御仓是规则内行为；牛攻熊空当天的进攻仓是 `attack_cash` 复用全天候状态相关 `classify_regime` 产生的口径问题，需要修复（本次只记录，不改生产业务代码）。

### 10.1 当天数据快照

宏观事实 `fact_macro_daily`：

| 日期 | `risk_condition` | `hs300_close` | `hs300_ma250` | `breadth60` | `up_ratio_ma10` |
|---|---:|---:|---:|---:|---:|
| 2018-10-15 | 1 | 3126.45 | 3801.97 | 6.48% | 35.04% |
| 2018-10-16 | 1 | 3100.97 | 3799.03 | 3.67% | 34.93% |
| 2018-10-17 | 1 | 3118.25 | 3795.97 | 4.76% | 33.54% |
| 2018-10-18 | 1 | 3044.39 | 3792.59 | 2.75% | 32.63% |
| 2018-10-19 | 1 | 3134.95 | 3789.52 | 7.14% | 32.70% |
| 2018-10-22 | 1 | 3270.27 | 3786.95 | 22.12% | 41.98% |

- 2018-10-18 原始宏观确实处于危险象限：沪深300 在 MA250 下方，且 `breadth60=2.75% < 30%`，`risk_condition=1`。
- 该日 `up_ratio_ma10=32.63%`，正好落在 **30%～35%** 的滞回带内，这是全天候和牛攻熊空出现不同牛熊判定的直接原因。

策略状态：

| 日期 | 全天候 state / regime / reason | 牛攻熊空 state / regime / reason |
|---|---|---|
| 2018-10-15 | defense / bear / defense_hold | cash / bear / bear_cash_hold |
| 2018-10-16 | defense / bear / defense_hold | cash / bull / initial_hold |
| 2018-10-17 | defense / bear / defense_rebalance | attack / bull / initial_buy |
| 2018-10-18 | defense / bear / defense_hold | attack / bull / attack_hold |
| 2018-10-19 | defense / bear / defense_hold | attack / bull / attack_hold |
| 2018-10-22 | defense / bear / defense_hold | cash / bear / cash_enter |
| 2018-10-23 | defense / bear / defense_hold | cash / bear / bear_cash_hold |

其他关键持仓数据：

- 全天候 2018-10-18：`cash_weight=0.50483351`，持仓仅 `512800 银行ETF华宝`，`weight=0.49516649`，`entry_date=2018-08-28`。
- 牛攻熊空 2018-10-18：5 只进攻 ETF（`510050`、`510180`、`510310`、`510360`、`512800`），单只权重约 `9.3%`，合计 `46.44%`，`cash_weight=53.56%`；这是 `attack` 状态按 overlay 暴露缩放后的结果。
- 2018-10-17 是轮动节点，也是允许建仓日（`trade_calendar` 序号 6803，`is_entry_node=True`、`is_rebalance_node=True`）；2018-10-18 不是调仓日（`is_rebalance=0`）。

### 10.2 全天候的 50% 银行 ETF 是防御规则，不是异常

`allweather-v11` 的防御规则要点（`backend/app/finance/allweather/engine/targets/defense.py`、`backend/app/finance/rankings/targets.py`）：

1. 防御不再配置国债，权益预算 `EQUITY_WEIGHT=1.0`；
2. 防御排名 `selected` 候选按逆波动率分配；
3. 单只上限为权益预算的 `50%`，无法分配的剩余留作现金；
4. 没有 `selected` 或排名缺失时保持现金（`defense_empty_cash` / `defense_missing_cash`）。

具体到 2018-10-17：

- 防御排名 `ranking_daily` 中只有 `512800 银行ETF华宝` 的 `status_kind=selected`；
- 其余第 2～12 名均为「MA60 水下」（`ma60_below`），按规则跳过，不进入 `selected`；
- 因而防御目标只有 1 只 ETF，单只受 50% 上限约束，目标为 `50% 512800 + 50% 现金`；
- 2018-10-17 交易账本显示对 `512800` 小额买入，权重从 `49.682875%` 回到 `50%`；
- 2018-10-18 不是换仓日，只做价格漂移：银行 ETF 当日下跌后权重变为 `49.52%`，现金变为 `50.48%`，对应弹窗中的 `50.0% / 50.48%`。

因此，红色背景下的全天气候持仓是**防御组合**，并非“熊市空仓策略”的进攻仓。

### 10.3 35%/30% 阈值的来源与历史

#### 10.3.1 引入时间

35% 和 30% 阈值不是本次本地改动新增的，而是基线提交：

```text
9f09723 feat(allweather): 熊市规则加入恐慌出清滞回并同步宏观图表  (2026-12-15)
```

该提交做了以下改动：

- `backend/app/core/contracts.py` 新增：
  - `PANIC_EXHAUSTION_UP_RATIO = 0.35`（进攻/现金转入防御：`<=35%` 不新开防御）
  - `PANIC_EXIT_UP_RATIO = 0.30`（已在防御：`<=30%` 的更深恐慌才允许退出防御）
- `backend/app/finance/allweather/engine/regime.py` 将原来的：

  ```python
  return BEAR if macro.risk_condition else BULL
  ```

  改为危险象限内再叠加 `up_ratio_ma10` 过滤，并引入 `prev_state` 相关滞回：

  ```python
  threshold = PANIC_EXIT_UP_RATIO if prev_state == DEFENSE else PANIC_EXHAUSTION_UP_RATIO
  if macro.up_ratio_ma10 <= threshold:
      return BULL
  return BEAR
  ```

- `docs/allweather-rules.md`、记录页背景/熊市区间、宏观图表同步按新执行口径展示，并升级当时的规则版本。

本次本地未提交改动对这两个文件的差异只有：

- `regime.py` 的一行注释：把“固定节点退出防御”改成“偶数允许日退出防御”；
- `contracts.py` 的 `EQUITY_WEIGHT` 从 `0.40` 改为 `1.0`（防御权益预算 100%、不配国债）；
- 阈值 `0.35` / `0.30` 本身未改动。

#### 10.3.2 设计意图

`up_ratio_ma10` 是当日上涨权益 ETF 占比的 10 日均值，常态约 50%。在危险象限里：

- `<=35%` 视为短期极端恐慌出清，避免在恐慌底部新开防御（避免刚转防御就遇到反弹）；
- 已经在防御中时，使用更低的 `30%` 作为退出阈值，形成滞回带，避免在 35% 边界附近反复切换（俗称“左右挨打”）。

这套规则原本是给**全天候防御进出**用的，属于“执行口径”，不是裸的每日风险象限定义：

| 口径 | 定义 |
|---|---|
| 裸宏观风险象限 | `risk_condition=True`（危险象限），不考虑 `up_ratio_ma10` 与当前持仓状态 |
| 全天候执行 regime | 危险象限 + `up_ratio_ma10` 过滤；且 `prev_state==DEFENSE` 用 30%，其余用 35%；对应 bear / bull |
| 记录页背景 | 读取全天候 `allweather_state_daily.regime`，并在危险象限但全天候判 bull 时单独标为「恐慌出清」 |

#### 10.3.3 和“之前规则”的关系

- **相对 9f09723（2026-12-15）之前**：确实规则变了。之前是 `bear = risk_condition`，没有 35%/30% 过滤；9f09723 之后才加入恐慌出清过滤与防御滞回。这是基线已经发生的规则演进，不是本次未提交改动引入的。
- **相对当前 HEAD 的全天候规则**：一致。当前 `docs/allweather-rules.md` 已明确写出 35%/30% 的定义，记录页红色背景/灰色「恐慌出清」也按该口径展示。
- **相对本次新增的牛攻熊空语义**：不一致，见下一节。

### 10.4 为什么红色背景下牛攻熊空还有仓位

牛攻熊空的实现位于 `backend/app/finance/allweather/runtime/peers.py`：

```python
if strategy == ATTACK_CASH:
    result = step_day(prev_state, facts, bear_target=CASH)
    return result, result.state_after
```

`step_day` 内部调用 `step.py` 的 `_classify_market`：

```python
return classify_regime(facts.macro, prev_state.state)
```

问题链路：

1. `attack_cash` 只会在 `cash` / `attack` 之间切换，永远不会进入 `defense`；
2. `classify_regime` 只有在 `prev_state == DEFENSE` 时才使用 30% 滞回，否则使用 35%；
3. 所以 `attack_cash` 在 2018-10-16～10-18 都使用 35% 阈值；
4. 这三天 `up_ratio_ma10` 分别为 34.93%、33.54%、32.63%，全部 `<=35%`，虽然 `risk_condition=1`，仍被判成 `BULL`；
5. 2018-10-17 恰好是偶数允许建仓日，`decision` 命中 `cash + bull + allow_entry`，触发 `initial_buy` 买入进攻组合；
6. 2018-10-18 不是调仓日，`bull + attack` 走 `attack_hold`，继续持有 5 只进攻 ETF；
7. 直到 2018-10-22 `up_ratio_ma10=41.98% > 35%`，才重新判为 `BEAR`，触发 `cash_enter` 清仓。

与此同时，全天候因为已经在 `defense`，使用 30% 滞回阈值：2018-10-18 的 32.63% `>30%`，仍判 `BEAR`，所以背景为红色。

也就是说：

- **背景红** = 全天候执行 regime 判熊，不是裸宏观 `risk_condition` 直接着色，也不是牛攻熊空自身的 regime；
- **牛攻熊空有仓位** = 它自身被 35% 恐慌出清线判成了 `BULL` 并建仓；
- 二者来自同一套 `classify_regime` 的 `prev_state` 分支，只是全天候和牛攻熊空的上一状态不同，导致同日判定分裂。

这不是我们给牛攻熊空定义的“牛市进攻、熊市空仓”。牛攻熊空的规则文档（`docs/allweather-rules.md` 伴生策略一节、记录页文案）写的是：

> 使用当日实际宏观；牛市沿用全天候的进攻轮动/目标/风控保护，进攻遇熊当日收盘立即清仓保持现金（`cash_enter`），熊市空仓期间继续持币（`bear_cash_hold`），转牛后在偶数允许建仓日重新进入进攻（`initial_buy`）；不进入防御状态。

按这段规则，2018-10-18 处于危险象限且 `risk_condition=1`，牛攻熊空不应该持有进攻仓。

### 10.5 修复方案待确认

本次只记录问题，不修改生产业务代码。回家后可按以下方案确认后再改：

#### 方案 A（推荐，语义最干净）：拆分“每日市场 regime”与“全天候防御滞回”

- 让 `classify_regime`（或新增独立的 `classify_market_regime`）只负责每日市场状态，输出不依赖策略当前状态，供记录页背景、牛攻熊空和其他伴生策略共用；
- 把全天候的 `prev_state == DEFENSE ? 30% : 35%` 滞回逻辑移到全天候自身的 `decision` / `step` 层，仅影响“是否允许防御退出”，不再改变基础市场 regime；
- 好处：背景、全天候、牛攻熊空对同一天的基础 regime 一致；牛攻熊空在危险象限遵循自身规则，不再把 35% 防御过滤当成买入信号；
- 成本：会影响全天候在 30%～35% 滞回带的部分历史状态/净值，需要升级 `ALLWEATHER_RULE_VERSION`，同步改文档/测试并全量重建全天候与三个伴生策略；属于规则变更，不能悄悄上线。

#### 方案 B（最小改动，只修牛攻熊空判定）：牛攻熊空按裸宏观危险象限判熊

- `attack_cash` 的牛熊判定直接使用 `risk_condition`（或传入不做恐慌出清过滤的 regime 判定）：
  - `risk_condition=True` → 熊市 → 现金 / `bear_cash_hold`；
  - `risk_condition=False` → 牛市 → 偶数允许建仓日 `initial_buy`、轮动节点 `attack_rotate`；
- 2018-10-16～10-19 都为 `risk_condition=1`，牛攻熊空会保持现金，2018-10-18 红色背景下不再有进攻仓；
- 需要重算 `attack_cash` 全历史，并确认 `nav`、`reason`、记录页曲线/指标/区间 Tab 都更新；建议同时升级规则版本并清理前端 IndexedDB 缓存；
- 代价：在「危险象限但全天候判 bull（恐慌出清灰色背景）」的日子，牛攻熊空会空仓，而全天候可能持有进攻，这是策略定义不同的正常结果，但页面文案最好说明“牛攻熊空按危险象限判熊”。

#### 方案 C（对齐全天气候执行 regime）

- 让牛攻熊空直接复用全天候的每日执行 `regime`（包括 35%/30% 过滤后的结果），则背景与牛攻熊空状态永远一致；
- 2018-10-18 全天候 `bear`，牛攻熊空会空仓，能解决截图问题；
- 但危险象限中 `up_ratio_ma10 <=35%` 的恐慌出清日，全天候会判 `bull`，牛攻熊空也会在偶数日重新进攻——这可能仍与“熊市空仓”的直觉冲突。除非确认“恐慌出清也算牛市”，否则不如方案 A/B 清晰。

### 10.6 修复后的验收点（供回家修改时对照）

以方案 B 为例，重建 `attack_cash` 后预期：

```sql
-- 2018-10-18 应为空仓（state=cash），而不是 attack_hold
SELECT strategy, date, state, regime, reason, cash_weight
FROM strategy_state_daily
WHERE strategy='attack_cash'
  AND date BETWEEN '2018-10-15' AND '2018-10-23'
ORDER BY date;

-- 2018-10-18 应无持仓行
SELECT COUNT(*) FROM strategy_position_daily
WHERE strategy='attack_cash' AND date='2018-10-18';
```

页面验收：

1. `/records` 选 2018-10-18：红色熊市背景仍由全天候 regime 决定；牛攻熊空持仓区应显示「空仓，无 ETF 贡献」，而不是 5 只 ETF；
2. 全天候防御仓仍为 `512800 银行ETF华宝` 约 50% + 现金约 50%，保持不变；
3. 检查 2018-10-15～10-23 牛攻熊空状态切换顺序，确认 `cash_enter` 只在实际熊市发生、`initial_buy` 只在实际牛市且偶数允许日发生；
4. 查看记录页五条净值曲线、夏普/卡玛/最大回撤、换仓区间 Tab「牛攻熊空策略」、日度弹窗是否仍能打开并对齐。

### 10.7 相关文件索引

- `backend/app/core/contracts.py`：`PANIC_EXHAUSTION_UP_RATIO` / `PANIC_EXIT_UP_RATIO` / `EQUITY_WEIGHT`
- `backend/app/finance/allweather/engine/regime.py`：`classify_regime`
- `backend/app/finance/allweather/engine/step.py`：`_classify_market`、`step_day`
- `backend/app/finance/allweather/engine/decision.py`：`decide_day`
- `backend/app/finance/allweather/runtime/peers.py`：`step_peer_day` 的 `ATTACK_CASH` 分支
- `backend/app/finance/allweather/engine/targets/defense.py`、`backend/app/finance/rankings/targets.py`：防御 100% 权益预算与单只 50% 上限
- `frontend/src/features/records/recordsChartOption.ts`：`chartRegimeOf`、背景/区间/提示框
- `frontend/src/features/records/recordsDanger.ts`：熊市区间（合并间隔）逻辑
- `backend/app/application/queries/records.py`：`/api/records/overview` 的 `regime` 取自 `allweather_state_daily`
- `docs/allweather-rules.md`：规则定义与伴生策略说明
