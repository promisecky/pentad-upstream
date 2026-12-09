# 每日数据 / 镜像 / 账单 / 交易记录：链路透明化设计

> 范围：定时器触发的每日数据生产、`fitted_* → strategy_*` 镜像投影、日度账本（账单）、
> 交易记录生成，以及它们在运行时的可观测性。
>
> 本文先定义现状和问题，再给出目标数据模型、API/UI 和分阶段落地方式；不代表已经实现。

## 1. 术语

| 术语 | 本文含义 | 当前实现 |
|---|---|---|
| 每日数据 | 日K、指数、份额、宏观事实、日度记录 | `pipelines/fetch/jobs.py`、`pipelines/build/macro_facts.py`、`pipelines/build/daily_records.py` |
| 镜像数据 | 从 `fitted_core_*` 投影到 `strategy_*` 的读模型 | `pipelines/build/strategy_sync.py` |
| 账单 | 三策略日度状态/持仓（`strategy_state_daily` / `position_daily`）及周月汇总 | `pipelines/build/ledger.py` |
| 交易记录 | 节点动作 `strategy_trade` + 日度原子成交 `strategy_trade_ledger` | `strategy_sync` / `ledger` |
| 定时器 | 00:20 份额链、18:30 收盘链、22:30 late 链 | `pipelines/refresh/scheduler.py` |

## 2. 当前链路

```text
scheduler tick（每 60s）
  → run_chain(slot)
    → 子进程：
        close_chain / shares_chain
          calendar
          etfs（清单/退市）
          daily（qfq + raw_close）
          index
          shares
          since = min(records_start, core_start)
          macro（窗口）
          core nodes（增量）
          daily records（窗口）
          warm screen
          sync_all:
            attribution.build（全量）
            delete/rebuild core/gated strategy_*（全量镜像）
            backfill_rankings（全量）
            defense_live.rebuild（since 增量）
            defense_normal 投影
            strategy_ledger.rebuild（全量账单/交易）
          macro breadth materialize
          warm defense
    → 父进程只更新一个 _STATE(stage/detail)
```

### 本地实测（生产快照，Mac）

| 步骤 | 耗时 |
|---|---:|
| `attribution.build` | 0.88s |
| `_sync_core_gated`（全量删除/重建 core/gated） | 0.60s |
| `backfill_rankings` | 0.26s |
| `defense_live.rebuild`（**全量**） | 88.0s |
| `defense_live.rebuild`（`since` 增量） | 包含在 sync_all 的 4.9s 内 |
| `strategy_ledger.rebuild` | 1.95s |
| `sync_all(since=最近日)` | 4.91s |

结论：**镜像/账单本身不慢，慢的是一次性全量防御重建和网络抓取**。但链路没有告诉用户“现在卡在哪个步骤、已经多久、抓了多少、为什么重算”。

## 3. 当前不透明的地方

1. **没有 run 身份**：只有内存里的 `_STATE`；进程重启后运行记录消失。
2. **没有步骤历史**：只有当前 `stage/detail` 字符串；看不到每步开始/结束/耗时/输入/输出。
3. **没有失败/重试历史**：冷却、attempt、失败原因只在内存；重启清零。
4. **没有数据新鲜度证明**：页面只能看到结果，不能确认 `etf_daily`/`index_daily`/账本各自到哪一天。
5. **没有镜像/账本对账**：`fitted_core_pick` 的节点目标、`strategy_holding` 的镜像、`position_daily` 的账单，运行时没有一致性检查；只有测试覆盖。
6. **手动与自动混在一起**：`slot=manual` 没有独立 run 记录，无法区分是谁触发了哪次全量。
7. **部分失败语义不清**：`skipped` / `failed` / 抓取失败但继续 / `done_with_warnings` 没有区分。
8. **“为什么重算”不可见**：`since`、`core_start`、`record_start` 只出现在日志字符串里，页面看不到。
9. **超时不可控**：只有子进程启动 60s 超时；整链没有硬超时，22:30 链曾跑到 20 分钟以上。
10. **交易/账单来源不可追踪**：节点动作 → `strategy_trade` → `trade_ledger` → 日度持仓，没有一条可展开的来源链。

## 4. 目标：Run Ledger + Step Ledger

新增两张运维事实表（append-only，不参与策略计算）：

```sql
CREATE TABLE pipeline_run (
    run_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,            -- scheduled_close / scheduled_shares / scheduled_late
                                   -- manual_bootstrap / manual_rebuild / catchup
    slot TEXT,                     -- close / shares / late / manual
    trigger TEXT NOT NULL,         -- timer / api / bootstrap / catchup
    status TEXT NOT NULL,          -- running / done / done_with_warnings / failed / timed_out / skipped
    reason TEXT,                   -- 为什么跑/为什么跳过
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_ms INTEGER,
    as_of TEXT,                    -- 运行结束后的官方数据日
    since TEXT,                    -- 本次从哪天开始重算
    attempt INTEGER NOT NULL DEFAULT 1,
    data_revision_before TEXT,
    data_revision_after TEXT,
    summary_json TEXT,             -- 关键计数/对账结果
    error TEXT
);

CREATE TABLE pipeline_step (
    run_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    name TEXT NOT NULL,            -- daily / index / shares / macro / core / records /
                                   -- mirror.core_gated / mirror.rankings / defense /
                                   -- ledger / breadth / warm
    status TEXT NOT NULL,          -- running / done / skipped / warning / failed / timed_out
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_ms INTEGER,
    input_json TEXT,               -- since/end/as_of/params
    output_json TEXT,              -- rows/nodes/trades/positions/blocked...
    error TEXT,
    PRIMARY KEY (run_id, seq)
);
```

可选 `pipeline_event(run_id, seq, ts, level, message, data_json)` 存关键事件（重试、跳过、警告）。

索引：`pipeline_run(started_at desc)`、`pipeline_run(status)`、`pipeline_step(run_id, seq)`。
保留期：例如 90 天，启动/收盘后清理旧 run。

### 4.1 统一 tracker

新增 `pipelines/runtime/tracker.py`：

```python
tracker = RunTracker.start(kind="scheduled_close", slot="close", trigger="timer", as_of=...)

with tracker.step("daily", input={"since": ..., "end": ...}) as step:
    result = raw_jobs.backfill_daily(...)
    step.output(rows=result["rows"], blocked=result["blocked"], last_bar=...)
```

- 子进程和 API 进程都能写（SQLite WAL，小表，事务短）。
- 调度器父进程创建 `pipeline_run`，把 `run_id` 传给子进程；
- 子进程每步写 `pipeline_step`；
- 父进程在结束时更新 run 状态；被杀/超时也要写 `timed_out`。
- 手动任务（bootstrap / `/api/dailypick/rebuild` / `/core/rebuild`）使用同一 tracker。
- `background.TaskRunner` 的 status 也携带 `run_id`。

### 4.2 每个步骤记录什么

| 步骤 | input | output |
|---|---|---|
| calendar | — | days |
| etfs | — | added/delisted |
| daily | since/end/final | rows/codes/blocked/last_bar/raw_coverage |
| index | since/end | rows/codes/last_date |
| shares | days/end | rows/last_date |
| macro | since/end | rows/last_date |
| core | start/end/rule_version | nodes/written/skipped |
| records | start/end | days |
| screen | date | rows/cached |
| mirror.core_gated | since | core_holdings/gated_holdings/trades/events |
| mirror.rankings | — | rows |
| defense | since | events/states/holdings/trades/rankings/factors/nav |
| ledger | since | days/positions/trades/segments/periods/as_of |
| breadth | date | rows |
| reconcile | — | checks[] |

### 4.3 运行结束的对账

每次 run 结束计算并写入 `summary_json`：

- 原始层：`etf_daily` / `index_daily`（000300）/ `etf_shares` 的最新日期；
- 事实层：`fact_macro_daily` 最新日、`fact_macro_breadth` 最新日；
- 镜像：最新节点 `fitted_core_pick` 的 held 集合 vs `strategy_holding` 同节点集合；
- 账单：`strategy_state_daily` / `position_daily` 最新日是否等于 `as_of`；
- 交易：`trade_ledger` 的 buy/sell 数量与节点 `strategy_trade` 的 buy/sell 数量差异（hold 不计）；
- 净值：`strategy_nav` 最新日是否等于账单日；
- 读模型：当前 `data_revision`、已预热的 key。

任一项不一致 → run 状态 `done_with_warnings`，并在 Schedules 页面标红；不阻塞下一次链。

## 5. API 与页面

新增只读接口：

```text
GET /api/data/runs?kind=&status=&limit=
GET /api/data/runs/{run_id}          # run + steps + events + summary
GET /api/data/freshness              # 各表最新日期/延迟/覆盖率
```

扩展：

```text
GET /api/data/schedules
  + current_run {run_id, slot, started_at, elapsed_sec, step, progress}
  + last_run {run_id, status, finished_at, duration_ms}
  + next_retry
```

页面：

- `/schedules`：
  - 当前运行卡：槽位、attempt、已运行多久、当前步骤、步骤进度；
  - 最近运行表：时间/类型/状态/耗时/as_of/摘要，展开看步骤时间线；
  - 数据新鲜度表：表 → 最新日期 → 延迟 → 状态；
  - 对账结果：镜像 vs 节点、账单 vs 净值、交易数量差异。
- `/jobs`：手动任务的 run 历史，与调度共用同一套表。
- `TodayDashboard`：右上角“数据截至 + 最近刷新状态”可链到对应 run。

## 6. 超时与部分失败

调度器目前只有子进程启动超时。建议：

- 每个槽位一个总超时（close 30m / late 30m / shares 20m）；
- 每个步骤一个软超时（网络抓取、core、sync、ledger 各自）；
- 父进程 watchdog：超时后 terminate 子进程，写 `timed_out`，记录当前步骤；
- 步骤级 `warning`：清单/指数/份额等 optional 抓取失败不阻断镜像/账本，run 标 `done_with_warnings`；
- 只有 core/mirror/ledger 失败才把 run 标 `failed`，进入现有冷却重试；
- 重试沿用 slot attempt，但每次 attempt 是独立 run_id，历史可追溯。

## 7. 顺手能修的透明/性能问题

1. **手动重建没有传 `since`**
   `pages/jobs/dailypick_admin.py` 的 `_sync_strategy_layer` 调用 `strategy_sync.sync_all(conn)` 没有 `since`，会触发全量 defense 重建（本地 88s，生产更久）。应传 `req.start_date` 或当前重建窗口起点。

2. **镜像 core/gated 全量删除重建**
   `strategy_sync._sync_core_gated` 每次删除全部 core/gated 再投影；账单 `ledger.rebuild` 也是全量。本地便宜，但 1C2G 上应记录耗时，并在无新节点/无 revision 变化时可跳过或增量。

3. **读模型预热不完整**
   链结束只预热 screen/defense；overview/compare/ledger 在 `data_revision` bump 后冷构建。应在 run 结束加 `warm_read_models` 步骤，并把结果写进 run summary。

4. **交易两条记录的口径要在 UI 说明**
   `strategy_trade` 是节点动作（含 hold），`strategy_trade_ledger` 是日度原子买卖；对账时只比较 buy/sell。透明化页面应明确这两条链的关系。

## 8. 分阶段落地

### Phase 1：最小可用（建议先做）

- `pipeline_run` / `pipeline_step` 表 + tracker；
- scheduler/chain 每步写 run/step；
- `GET /api/data/runs` + `/api/data/schedules` 当前/最近 run；
- `_sync_strategy_layer` 传 `since`；
- 整链总超时。

### Phase 2：对账与新鲜度

- run 结束对账 summary；
- `/api/data/freshness`；
- Schedules 页面运行历史/步骤时间线/新鲜度卡；
- `done_with_warnings` 语义。

### Phase 3：优化

- 镜像/账单的 no-op 指纹与增量；
- 读模型预热纳入 run；
- run 表保留期与清理；
- 结构化日志带 `run_id`。

## 9. 验收标准

- 任一次定时/手动运行都能在 `/schedules` 看到 run_id、触发者、状态、耗时、每步 input/output。
- 失败/跳过/警告/超时有明确状态，不再只有一句 `detail`。
- 页面能回答四个问题：
  1. 最新数据到哪一天？
  2. 这次为什么重算/为什么跳过？
  3. 每一步跑了多久、写了多少行？
  4. 镜像、账单、交易、净值是否对得上？
- 进程重启后历史 run 仍可查，内存 `_DONE` 丢失不影响展示。
- 22:30 链卡住时可在页面上看到当前步骤和已耗时，并可超时终止。
