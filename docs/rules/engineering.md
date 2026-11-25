# 软件工程规则

## 单一事实源

- 一个概念只能有一个 canonical entity：
  - 市场状态：`fact_macro_daily`
  - 核心因子：`factor_core_daily`
  - 防御因子：`factor_defense_daily`
  - 排名：`strategy_ranking`
  - 节点状态：`strategy_state`
  - 节点目标持仓：`strategy_holding`
  - 节点动作：`strategy_trade`
  - 事件：`strategy_event`
  - 净值：`strategy_nav`
  - 日度有效状态：`strategy_state_daily`
  - 日度实际持仓：`strategy_position_daily`
  - 原子成交：`strategy_trade_ledger`
- 页面不得自行重算策略；只读 API/实体。
- 周/月交易与收益只能从 `strategy_*_daily` 的日度持仓 / 原子成交聚合，不得再写一套周度交易事实；周/月收益按日度持仓逐日复利，不读官方 `strategy_nav`（官方净值只用于 Backtest/Compare）。

## 分层

```text
domain/       实体、策略状态机、日频执行引擎；无 I/O
data/store/   原始层/仓储
services/     计算、评分、策略仓储
pages/        API 适配
frontend/     只读展示
```

- 领域层不依赖 FastAPI/SQLite。
- 仓储不写业务规则。
- 状态机、segment、收益计算必须是纯函数，可单测。

## 迁移

- 新表先写、旧表保留兼容；对账后再切。
- 回填幂等；同一 signal_date 重复执行结果一致。
- 静态 JSON 只能作为迁移输入，不能成为生产页面数据源。
- 任何旧数据迁移必须标注 `source='legacy'`，不能伪装成引擎结果。

## 测试

- 新规则先写失败 fixture。
- 后端：
  ```bash
  ../.venv/bin/ruff check .
  ../.venv/bin/python -m pytest -q
  ```
- 前端：
  ```bash
  npm run lint
  npm run build
  ```
- 影响 UI：必须做 API + DOM 字段断言，不能只看截图。
- 影响核心时间语义：必须加 segment 边界测试。

## API

- 统一新 API `/api/strategies/*`。
- 旧 `/api/dailypick/*` 只做兼容。
- 返回字段必须能支撑页面所有列/控件；页面不允许自己猜。
- 时间区间字段必须明确：`return_end`、`segment_start/end`。

## 当前验证命令

```bash
cd backend
../.venv/bin/ruff check .
../.venv/bin/python -m pytest -q
cd ../frontend
npm run lint
npm run build
```

前端字段验证：至少覆盖策略切换、二级菜单、事件展开、K 线结束日、空仓 0.00%、基准列。
