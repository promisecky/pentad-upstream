# Strategy 页面

- `today/`：`/strategy/today`，三策略今天、盘中预演、收盘筛选、防御排名。
- `trades/`：`/strategy/trades`，周/月台账、单策略日账本、节点/事件。
- `backtest/`：`/strategy/backtest`，三策略 + 沪深300 对比。
- `router.py`：只做 include_router 聚合。

共享读取逻辑在 `pages/strategy/common.py`；评分与策略规则在 `domains/scoring`、`domains/strategy`。
