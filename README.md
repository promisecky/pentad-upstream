# Pentad · 数据字典

从 Pentad 主项目中拆出的**数据字典-only** 前后端：只保留六类事实的浏览能力，
不包含其他策略状态机或回测；记录页只展示全天候自身的日度状态、净值、持仓与成交。
后端包含事实读取、数据生成链路与薄调度；今日页额外提供全天候盘中调仓预估
（与正式日度共用同一引擎，只读不落库）。

## 页面

左上角 `Pentad` logo 点击进入首页 `/`；一级导航是「今日 | 记录 | 运维 | 文档」：

- 「首页」阐述框架核心思想：宏观量化牛熊、两套策略、牛熊执行映射
- 「首页」和「今日」的「熊牛说明 / 策略说明 / 因子说明」跳到 `/docs` 对应文章
- 「今日」直接进入 `/dictionary/today`
- 「记录」直接进入 `/records`：全天候走势、换仓区间与日度明细；进攻权重叠加沪深300 20日波动率渐进减仓 overlay 与行业/主题 ETF 份额过热结构乘数（信号每日计算，仅在固定 5 日进攻节点调整，规则版本 allweather-v5）
- 「运维」点击下拉，包含「交易日历」「数据字典」「定时任务」三个入口
- 「文档」直接进入 `/docs`：宏观四象限、两套策略、市场课（知止/勿空/智勤）
- 市场课三篇带静态教学图（2026 / 2024 / 2021–2024）：数据由
  `backend/scripts/build_market_lessons.py` 从当前库生成；纯进攻为当前引擎的强制进攻反事实，
  熊市空仓为“红色危险背景合并区间内持币、其余时间跟随纯进攻”，
  折线右端直接标注区间收益率，图下附区间收益/最大回撤对比表；
  三篇的红色背景均按相邻间隔 ≤5 个交易日合并为熊市蒙版，标签与记录页一致（`xx日 · 沪深300最大回撤`）；
  悬停可看宏观、组合状态和 ETF 持仓/贡献；图表不新增实时接口
- 进攻因子页带真实 ETF 选择器 + 六因子图例：选择范围为 A 股指数型股票 ETF，真实图走只读
  `/api/etfs`、`/api/etfs/{code}/kline`、`/api/etfs/{code}/shares`；价格因子用 K 线，份额用折线，
  成交额用柱状图，MACD 用 DIF/DEA + 量柱。有利/不利图仍是模拟路径，只解释方向；
  `dd60` / `z20` 的名字与实际方向相反，页面已明确标注
- 数据字典页头部保留「数据链路」入口

运维页内分「交易日历 / 数据字典 / 定时任务」三个 Tab；数据字典内部再分 ETF / 宏观 / 排名 / 全天候日度四个冷库子页：

| 路由 | 内容 |
|---|---|
| `/` | 首页 · 框架核心思想：宏观牛熊、两套策略与执行映射 |
| `/docs` | 文档 · 宏观四象限、两套策略、进攻/防御因子与市场课 |
| `/dictionary/calendar` | 交易日历（月/年视图）；独立刷新，不参与业务生成 |
| `/dictionary/today` | 今日数据：宏观快照、全天候策略执行、当前持仓与最近收益、当前排名；同时展示当日与本段区间收益 |
| `/dictionary/data/etfs` | 冷库 · ETF 清单、日/周/月 K、MACD、份额；独立份额回补 |
| `/dictionary/data/macro` | 冷库 · 宏观日度、广度、MA60 水位 |
| `/dictionary/data/rankings` | 冷库 · 每日进攻/防御排名与因子明细 |
| `/dictionary/data/allweather` | 冷库 · 全天候日度状态、持仓、盈亏与成交 |
| `/dictionary/schedule` | 运维 · 定时任务：五个定时任务的时间、倒计时/运行进度、动作、写入表与 Python 方法 |
| `/records` | 记录 · 全天候净值/回撤走势、宏观四象限背景、换仓区间与日度持仓/成交 |
| `/etf/:code` | 单只 ETF 详情 |
| `/ops/pipeline` | 数据链路观测：调度状态、数据水位、任务历史；手动写操作在日历/数据字典页 |

旧地址 `/dictionary/etfs|macro|rankings|allweather` 会重定向到对应的 `/dictionary/data/...`。
数据字典的冷库页优先读取本地已有数据，唯一重建入口是全量重建；份额回补是 ETF 子页的独立 T+1 任务。

“今日数据”展示盘中 snapshot 和盘后拼链的结果：

- **盘中快照**：宏观与排名采样，只写 `today_snapshot` / `fact_macro_intraday`。
- **盘后结算**：把当日最终 ETF、宏观、排名和全天候结果追加/更新到冷库。
- **当前持仓**：始终取最近一次正式记录，盘中不变；同时展示最近正式日的 ETF 级收益归因
  （按开盘前/换仓前持仓）和收盘后当前持仓（换仓后）。
- **文档入口**：宏观卡的「熊牛说明」、策略卡的「策略说明」、进攻/防御排名标题旁的「因子说明」
  分别跳到 `/docs` 的对应文章。

“记录”页只读 `/api/records/overview`：按日返回全天候净值、回撤、沪深300 相对净值、
宏观四象限输入和每日 ETF 贡献；响应同时带 `meta.latest_date/rule_version/qfq_revision`。
下方换仓区间由前端按 `is_rebalance` 聚合，悬停图表可查看当日状态、全天候与沪深300区间累计收益、ETF 涨跌/贡献，
点击日度行可查看当日状态、持仓归因与成交。

记录页把每日原始行缓存在浏览器 IndexedDB：首次加载所选区间后，后续进入只拉最近
10 个自然日做增量；切换起始日时只补本地未覆盖的日期缺口。`drawdown`、`hs300_nav`、
`hs300_drawdown`、`start_nav`、`start_hs300` 相对请求起点，读取缓存时按后端同一口径重算。
规则版本/复权修订变化、缓存超过 7 天或点击“刷新历史”时清空重拉；IndexedDB 不可用时
自动退化为普通网络请求。

工具栏可把当前自定义起始日保存为浏览器本地快捷区间，和近1年/近3年/全部并列展示并支持删除；
截止始终为最新交易日。头部指标包括区间累计、最大回撤、夏普比率和卡玛比率，夏普按日收益
年化且无风险利率按 0，卡玛为区间年化收益除以最大回撤绝对值。

记录页红色背景与虚线框按执行口径标出引擎判定的熊市区间（危险象限叠加 35%/30% 恐慌出清滞回，
普通危险象限但未判熊的日子显示灰色“恐慌出清”背景）：相邻熊市段之间非熊市间隔不超过 5 个交易日时
合并为一个展示区间（仅影响红框、标签与下方明细分组，不改变每日 `regime` 与底层背景），合并区间
的跨度包含短暂间隔，实际熊市天数与原始段数在悬停浮层/明细提示中保留。超过 10 个交易日的区间必标
交易天数与沪深300区间内最大回撤，较短区间按空间尽量标注；悬停熊市区间内的日期会在浮层展示本段
熊市时长、实际熊市天数与当前第几天，卡片底部同时展示当日策略回撤与沪深300回撤（与下方回撤曲线的悬停点一致）。
下方“熊市区间”明细列出全部展示区间，`≥` 表示起点早于所选区间，
`+` 表示截至最新仍在进行。

图表上方的“区间统计”按钮用于进入拖选模式：在图表上按住鼠标拖动选择开始和结束日期，页面按起始日收盘
为基准显示区间交易日数、全天候策略涨跌幅、沪深300涨跌幅及相对收益（纯前端按已加载日级记录计算，只读）；
再次点击“退出区间统计”或“清除”可移除选区并恢复正常点击日期查看明细。

## 目录

```text
backend/
  app/
    core/          连接、配置、时钟、锁、运维表
    finance/       金融数据与计算内部实现（不依赖 HTTP/调度）
      calendar/    交易日历
      marketdata/  ETF/指数/份额/复权/行情
      macro/       宏观事实
      rankings/    进攻/防御评分与排名事实
      allweather/  纯引擎 + 事实适配 + 编排
      today/       盘中快照/今日读模型
      api.py       金融内部服务 Protocol
      schema.py    L1/L2/L4 建表
      universe.py  标的池过滤
    application/   业务用例与读模型
      commands/    写用例：日历/ETF/份额/盘后确认/盘中快照/重建
      queries/     只读读模型：记录/今日/换仓
      runtime/     任务执行器/数据水位/Ops 状态
      seed/        预热种子导出与恢复
    scheduler/     薄调度：时间表 + 轮询线程
    api/routers/   HTTP 适配
      dictionary/  数据字典只读资源：calendar/etfs/macro/rankings/allweather
      pages/       页面读接口：today/records
      ops/         运维状态、定时任务与手动触发
    composition.py 组合根
    main.py        FastAPI 入口
  tests/           冒烟 + 应用/调度/任务测试
  requirements.txt
  pytest.ini
  ruff.toml
frontend/
  src/
    app/           路由/壳/Providers
    api/           HTTP client + types
    features/      calendar/today/records/etfs/macro/rankings/allweather/dictionary/ops
    shared/        格式化/图表/排名组件
    theme/
data/              本地 DB 快照（默认 PENTAD_HOME）
```

分层约定：

- `finance/` 只放金融数据和计算，不 import HTTP、调度、应用层。
- `application/` 按业务动作编排：刷新日历、补份额、重建、盘后确认、盘中快照。
- `scheduler/` 只决定“什么时候调用哪个用例”，不含金融规则。
- `api/routers/` 只解析参数、调用 application 用例（写）或 finance 只读模型（读），返回 JSON。
- 只有 `composition.py` 负责把各层接起来。

## 运行

要求 Python 3.9、Node 18+。

```bash
# backend
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --port 8003

# frontend（另开终端）
cd frontend
npm install
npm run dev          # http://127.0.0.1:5177，/api 代理到 8003
```

`PENTAD_HOME` 可重定向数据目录（默认 `<project>/data`），数据库文件为
`<PENTAD_HOME>/dailyscope.db`。如需冷启动，可单独放一份生产快照到 `data/`；
快照本身不入库（`data/*.db` 已在 `.gitignore` 中排除），迁移时请单独拷贝。

### 预热种子

代码库自带 `backend/seed/`（gzip CSV + manifest），包含 ETF 清单/分类、行情/份额/复权、宏观事实、排名与全天候日度记录；空库可先还原种子，再只补截止日后的增量：

```bash
cd backend
.venv/bin/python scripts/restore_seed.py          # 按当前 PENTAD_HOME 还原
.venv/bin/python scripts/build_seed.py --src ../data/dailyscope.db  # 重新生成种子
```

`POST /api/ops/rebuild` 默认 `use_seed=true`：种子覆盖到最新交易日时只还原、不再全量拉取；
种子未覆盖到请求截止日时，仅对截止日之后做增量。若需要按当前引擎规则重算全部全天候历史，
请求中带 `reset_allweather=true` 即可（历史事实直接来自种子，无需重新联网抓取）。

构建：

```bash
cd frontend
npm run lint
npm run build        # tsc + vite build
```

## 数据生成与调度

后端包含一条手动重建链路和五条定时任务：

- 每日 00:05 同步 ETF 清单（新标的入库、长期缺席标的标记退市）。
- 每日 00:10 刷新交易日历（独立任务）。
- 每日 00:10 补上一个交易日份额（T+1；周五份额在周六 00:10 拉）。
- 交易日 09:15–15:05 每 60 秒盘中 snapshot（仅定时任务触发；同一批行情统一写入宏观、排名与策略 preview，只写 snapshot）。
- 交易日 18:30 / 22:30 盘后 official（仅收盘后数据 patch：最终行情 → 宏观 → 排名 → 全天候 append）。

全量重建是手动动作（`POST /api/ops/rebuild` 或 `/ops/pipeline` 页面），不是定时任务。
“运维”页的「定时任务」Tab 展示上述五个任务的下一次执行时间、倒计时/运行进度、动作、写入表和 Python 执行方法。
调度器可通过 `PENTAD_ENABLE_SCHEDULER=0` 关闭；同一数据目录用 `scheduler.lock` 防止多进程重复调度。

重建、每日增量、盘中快照与拼接的完整设计见
[`docs/data-pipeline.md`](docs/data-pipeline.md)；全天候引擎的决策规则与三种运行模式见
[`docs/allweather-rules.md`](docs/allweather-rules.md)；宽基 ETF 一级市场库存周期的长周期研究见
[`docs/broad-etf-inventory-cycle.md`](docs/broad-etf-inventory-cycle.md)。

## API

- `/api/calendar/meta|month|year`
- `/api/etfs`、`/api/etfs/coverage`、`/api/etfs/quotes`、`/api/etfs/{code}/history|kline|macd-states|shares`
- `/api/macro/daily|overview`
- `/api/rankings/meta|days|factors|runs`、`/api/rankings`
- `/api/today`（今日页实时总览：status / calendar / macro / strategy / official / rebalance）、`/api/today/context`（排名快照与最近换仓区间统计）
- `/api/allweather/days`、`/api/allweather/days/{date}`
- `/api/ops/status|tasks`、`/api/ops/calendar/refresh|shares/backfill|rebuild|settle|snapshot`
- `/api/health`

## 测试

```bash
cd backend
.venv/bin/ruff check .
.venv/bin/python -m pytest -q
```

测试使用临时 `PENTAD_HOME`，不访问网络、不触碰 `data/` 下的快照。

## 范围外

- 策略引擎只剩**全天候（allweather）**一套；不包含 `core` / `gated` / `defense`
  三套策略的状态机、节点、账本、NAV、回测与交易记录。
- 每日排名里的“进攻/防御”只是全天候选股和字典展示用的排名事实，不是三套策略。
- 包含盘中排名快照，但只写 snapshot，不写官方 `ranking_*` 表；仅保留全天候盘中预估。
- 不接券商、不做真实下单；预估和执行建议都只展示。
