# Pages（页面层）

一级目录 = 前端页面；页面内再按功能拆。HTTP 只读实体，不在页面里重算策略。

| 前端页面 | 后端目录 | 页面内功能 |
|---|---|---|
| `/strategy/today` | `pages/strategy/today/` | overview、live、screen、defense、dailypick |
| `/strategy/trades` | `pages/strategy/trades/` | ledger、nodes、events |
| `/strategy/backtest` | `pages/strategy/backtest/` | compare |
| `/macro` | `pages/macro/` | overview、live |
| `/etfs`、`/etf/:code` | `pages/etfs/` | catalog、detail、kline、shares |
| `/jobs`、`/schedules` | `pages/jobs/` | tasks、schedules、readiness |
| `/architecture` | `pages/architecture/` | spec、read-model clear |
| `/factors` | 无独立目录 | 调用 `pages/strategy/today/dailypick.py` 的防御篮子 |
| `/`、`/lessons` | 无后端 | 纯前端 |

跨页面共享的评分/策略/行情在 `domains/`；后台写数据在 `pipelines/`；旧层在 `legacy/`。
