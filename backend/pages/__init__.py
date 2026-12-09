"""页面层：一个前端页面一个目录，页面内再按功能拆。

- pages/strategy/today     ↔ /strategy/today（今日三策略、盘中、筛选、防御）
- pages/strategy/trades    ↔ /strategy/trades（周月台账、单策略账本、节点）
- pages/strategy/backtest  ↔ /strategy/backtest（三策略 + 沪深300 对比）
- pages/macro              ↔ /macro
- pages/etfs               ↔ /etfs、/etf/:code
- pages/jobs               ↔ /jobs、/schedules
- pages/architecture       ↔ /architecture

HTTP 出口只放在页面目录的 router；跨页面计算在 domains/，后台写数据在 pipelines/。
"""
