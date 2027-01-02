# 日内分钟档案 × 机构共识簇：生产化收尾方案

> 状态：**A/B/C 三阶段全部完成**（2027-01-02）。
> A：表迁移/用例拆分/档案优先取数/补 0 口径修正/路由与前端切换，ruff+pytest 201 全绿。
> B：ECS `pentad-daily-minutes.timer`（Mon..Fri 15:35）已启用，试跑 12-31 采 1381 只/32.9 万行，
> OSS 通道验证通过；旧 dump 单元已 disable，历史目录挪至 `/root/pentad-minutes-old`（待确认后清理）。
> C：生产后端已升级（7aa71f0），`PENTAD_MINUTES_DIR=/root/pentad-minutes` 注入 pentad.service；
> etf_dejavu 126 万行 + fact_macro_hpi_daily 2783 天回填完成；生产重跑 12-31 任务链
> written=1354=archive 命中、0 联网兜底、象限写入成功；前端已发布（/pentad/ 200）。
> 下个交易日（01-04 周一）19:10 任务链将首次自动运行。
> 四个板块按数据流顺序衔接：
> 采集（pentad-minutes）→ 消费（etf_dejavu）→ 派生（HPI 事实）→ 调度与部署。
> 原则不变：单一写者、只读边界、破坏式迁移、簇是温度计不是开关。

## 0. 目标数据流（总览）

```
[腾讯 m1 / 东财 trends2]
        │ 15:35 盘后（ECS timer）
        ▼
pentad-minutes · daily_collect
        ├─ 本地 daily/etf_mins_{day}.jsonl.gz（滚动 31 天）──┐
        └─ OSS etf-mins-daily/（永久冷归档）                 │ 文件契约（唯一接口）
                                                            ▼
pentad 后端 · 19:10 一个 TaskRunner 任务，内部串行两个用例：
  ① RefreshEtfDejavu(day)      分钟输入=档案优先，腾讯进程内兜底
        └─ 写 etf_dejavu（marketdata 域，唯一写者不变）
  ② RefreshMacroHpi(day)       纯表计算（etf_dejavu + etf_daily + 日历，不联网）
        └─ 写 fact_macro_hpi_daily（macro 域新表，唯一写者）
```

关键分工判断：**分钟档案只喂 dejavu 一层**；HPI 象限层是"表到表"的派生，
断掉对分钟档案的直接依赖——这样档案断供只影响当日 ratio，不影响历史象限重算。

## 1. pentad-minutes 服务器端部署与拉取

**落点**：与 pentad 生产同机 ECS（已有 systemd 布局经验）。

- 单元：`pentad-daily-minutes.service`（oneshot）+ `.timer`（Mon..Fri **15:35**，
  从 15:20 后移，给收盘集合竞价 bar 落库留余量；`Persistent=true` 补跑）。
- 资源护栏（沿用 dump 实例纪律）：`CPUWeight=10`、`MemoryHigh=700M/MemoryMax=900M`，
  采集让路生产。单轮 ≈1400 只 × 1 请求，腾讯 m1 主源 3~5 分钟。
- 输入边界：只读 `PENTAD_DB`（`mode=ro`）取 `is_equity_etf` 股票池与 `trade_calendar`
  交易日判断；**永不写主库任何表**（现状已如此，写进 README 作为契约）。
- 产物契约（两仓库唯一接口，版本化在本文件）：
  - 路径 `{PENTAD_MINUTES_DIR}/daily/etf_mins_YYYY-MM-DD.jsonl.gz`；
  - 每票一个 gzip 成员（崩溃安全）；字段 `code,bar_time,open,high,low,close,vol,amount,source`；
  - 单位：vol=股（腾讯手×100 已在采集端处理）、amount=元（腾讯源为 null）、
    bar_time=区间结束时刻、**价格为未复权原始价**（复权铁律：跨日收益一律走 etf_daily）。
- 保留策略：本地滚动 31 天；OSS `pentad-stable-file/etf-mins-daily/` 永久（冷归档 0.015元/GB/月）。
- 历史回填通道（低频、手动）：官方月度包 → `scripts/ingest_dump.py` → OSS `etf-mins-dump/`。
  **ECS 不保存 8 亿行全量档案**（磁盘/IO 预算不允许），ECS 只有 31 天滚动窗口；
  研究用全量在 Mac + OSS。
- **三层架构定稿（2027-01-02 用户决策）**：OSS `pentad-stable-file` = 原始层（永久唯一事实源：
  月度包/merged 单文件/daily/legacy gz）；pentad 主库 = 应用层（`etf_dejavu`、
  `fact_macro_hpi_daily` 等物化事实）；ECS = 算力通道——后续因子演化需要原始分时时用
  `pentad-minutes/scripts/pull_oss.py` 从 OSS **内网端点**按需拉取（同区域免流量费，
  merged 5.7G 分钟级，默认落 `/root/pentad-data/minutes/`），用完可不常驻。
  月度包持续演化节奏：官方包月更（手动）+ daily 自采（15:35 自动）双轨，缺月先 daily 后补包。
- 收尾清理：`pentad-dump@a/@b`、`pentad-minutes.service`（tushare 常驻抓取）确认资质
  已到期后 disable+mask，单元文件保留作历史。

## 2. pentad 主体如何利用 minutes 数据

**新增唯一消费点**：`finance/marketdata/dejavu.py::load_archive_bars(day, codes)`。

- 读 `PENTAD_MINUTES_DIR`（env，默认未配置=功能关闭，本地开发行为不变）下的当日
  jsonl.gz，按既有槽位口径对齐成 `(prices, volumes)`（09:30~14:59、跳午休、
  11:30/15:00 集合竞价 bar 不进窗口），复用 `compute_ratio` 纯函数，零改动。
- `refresh()` 的取数顺序改为：**档案优先 → 单票缺档时用进程内腾讯 m1 兜底**；
  `source` 列区分 `archive` / `tencent_m1`，回执统计两路命中数。兜底路径保留的理由：
  采集器挂掉时产品仪表不断供；代价是同一分钟数据允许两个来源，但**etf_dejavu 的
  写者仍唯一**（RefreshEtfDejavu），不违反单一写者。
- f5 / pct_2y 派生窗口逻辑不变（交易日历窗口，纯表计算）。
- 冷启动：不把原始档案搬上 ECS，而是把已算好的 `etf_dejavu` 表（本地 126 万行，
  gzip CSV ≈30MB）随 seed 通道进生产库，此后每日增量。回填脚本
  `scripts/backfill_etf_dejavu.py`（Tushare 精确口径）继续作为历史重建工具保留。

## 3. 定时任务如何更新机构共识簇

- **一个 job、两个用例、串行执行**：`scheduler/plan.py` 3.5 号任务保持交易日 19:10
  （18:30 结算之后、当日 L1 已定），key `etf_dejavu:{today}` 不变；lambda 内先
  `dejavu.run(day)` 再 `hpi.run(day)`，同一 TaskRunner 槽位，天然串行幂等。
- `RefreshEtfDejavu.run` 瘦身为只写 `etf_dejavu`（现有 `write_quadrant` 调用移出）。
- 新用例 `application/commands/hpi.py::RefreshMacroHpi`：
  - 输入：`EtfDejavuReader` + `AllWeatherReader`(或 MarketDataReader 取日线收盘) +
    `CalendarReader`，全部只读；
  - 输出：`{"day", "written": bool, "missing_legs": [...]}`；三腿任一缺 pct_2y →
    不写行（断档如实反映），回执进 `ops_task_run`，Ops 页可见；
  - `composition.py` 注入，Protocol 走 `MacroWriter.upsert_hpi / MacroReader.hpi_series`。
- 失败语义汇总：分钟采集失败 → 兜底路径接上；兜底也失败 → 当日 written 少、
  象限可能缺行；缺行不补 0、不插值（台账诚实原则）。
- 测试：`test_scheduler_plan.py` 更新断言（一个 key、两个动作）；新增
  `test_hpi_refresh.py`（注入表数据 → 断言象限行与缺腿行为）。

## 4. 机构共识簇纳入宏观事实表结构

**域归属修正**：`hpi_quadrant_log` 是市场级 L2 事实（与 fact_macro_daily /
fact_macro_breadth / fact_macro_split_* 同域），现居 marketdata 域属历史偶然。
破坏式迁移（单人项目，不留别名）：

- 新表 **`fact_macro_hpi_daily`**，DDL 入 `finance/data/macro_schema.py`
  （T_FACT_MACRO_HPI 常量，模板：docstring→T_*→SCHEMA→ensure_schema）。
  列沿用现表：`date` PK, `idx_pos/idx_herd/off_pos/off_herd/def_pos/def_herd`,
  `mkt_hf, mkt_n, s1, s2, split, generated_at`。
- 代码搬迁：`compute_quadrant / upsert_quadrant / quadrant_series` 从
  `marketdata/dejavu.py` → `finance/macro/hpi.py`；`marketdata_schema.py` 删除
  `T_HPI_QUADRANT`；数据迁移脚本一次性搬 2783 行后 DROP 旧表。
- 读路径迁移：`GET /api/etfs/hpi/quadrant` → **`GET /api/macro/hpi`**
  （routers/dictionary/macro.py；client.ts / useMacroDaily.ts / 两个卡片组件同步）；
  `Readers` 里 dejavu 与 macro 的字段各归各位。
- **与 macro numpy 重建的边界**：`run_macro_numpy` 不重建 HPI——它的输入是 L1 日线，
  HPI 的输入是 `etf_dejavu`（生命周期不同、可用性不同）。象限区间重建唯一入口是
  `scripts/backfill_hpi_quadrant.py --since`（改写新表）。此边界写进
  `docs/data-pipeline.md` §15 能力表。
- 下游消费预留（本次只留接口不实现）：
  - Today `macro` 节 pass-through 当日 hpi 行（DecisionPipelineCard 未来引用）；
  - 记录页宏观四象限背景可选叠加簇密度；
  - 密度线（S1 20日 / S2 10日）保持**前端纯计算**——密度是视图不是事实，不物化。

## 4.5 重建设计：表是档案的投影（2027-01-02 增补，用户提出）

与全天候同构的双入口——**日更 patch（19:10）走当天文件，初始化 rebuild 走历史文件，
共享同一计算核（compute_ratio）与同一写入口（upsert_rows）**：

```
分钟档案（不可变真相源）
  ├─ etf_mins|dump/etf_mins_1min_YYYY-MM.parquet   官方月度包（历史主体）
  └─ daily/etf_mins_YYYY-MM-DD.jsonl.gz            自采日文件（补最新月空窗）
        │ RebuildEtfDejavu(start, end)             POST /api/ops/dejavu/rebuild
        ▼ 阶段一：逐日逐票 compute_ratio（补 0 口径，source='rebuild'）
   etf_dejavu ──阶段二：recompute_windows 全表重算 f5/pct_2y──▶ （日历窗口，与 _derive 逐位一致；
        │                                                      补插历史必然改变后续分位，故整窗重放）
        ▼ RefreshMacroHpi.run_range（纯表重放）
   fact_macro_hpi_daily
```

要点：
- **执行位置（2027-01-02 用户决策）**：rebuild 一律在 Mac 研究机执行（档案全量在本机，
  且 TaskRunner 单槽——生产机上跑小时级重建会阻塞 19:10 链与结算重试），产物 CSV 搬运进
  生产库；**生产只做每日 patch**。Ops 端点保留为应急能力（小数据量/档案已在 ECS 时用）；
- **拉文件是运维步骤，不进任务**——rebuild 只认约定目录（OSS 冷归档按需 pull_oss/直传落盘）；
- **不塞进 RebuildAllData**：输入层（分钟文件 vs L1 表）、耗时（小时级 vs 分钟级）、
  触发场景（档案/口径变了 vs 日线坏了）都不同，作为并列的第二重建入口；
- 使用场景：新机器冷启动、compute_ratio 阈值/槽位规则迭代后的全量重放、档案修复回灌；
- 口径一致性由 `recompute_windows` 与 `_derive` 逐位对齐保证（上中位、严格小于、
  min_periods 3/200），E2E 验证见阶段 A 提交记录。

## 5. 实施顺序与验收

| 阶段 | 内容 | 验收 |
|---|---|---|
| A（本机） | 第 2/3/4 节全部代码迁移 + 测试 + docs/CLAUDE.md 同步 | ruff + pytest 全绿；面板/详情页数据与迁移前逐字段一致 |
| B（ECS） | pentad-minutes 部署（venv + 单元 + timer），观察 3 个交易日 | OSS 出现 3 个日文件；主库零写入 |
| C（ECS） | pentad 后端链路部署（etf_dejavu 回填 + 19:10 job + 前端 build） | 生产面板连续；兜底/档案 source 比例正常 |
| D（持续） | 台账观察至 2027 年底，预注册复验（S1 严格版跑一次；绿簇攒满 20 episode） | 复验通过才讨论接入决策（提前建半腿进攻） |

**待确认（执行闸门）**：① B/C 的上线时间窗（此前指令是 dejavu 链路暂不部署）；
② ECS 磁盘预算（31 天 gz ≈150MB，无压力，但确认 /root 余量）；
③ 兜底腾讯抓取是否保留（建议保留，source 标记区分）。
