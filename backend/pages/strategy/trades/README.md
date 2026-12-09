# Strategy / Trades（`/strategy/trades`）

| 文件 | 功能 |
|---|---|
| `router.py` | `/api/strategies/ledger`、`/{id}/ledger`、`/{id}/nodes`、`/{id}/events`、`/{id}/trades` 等 |
| `../common.py` | 区间收益、节点排名、防御段拼接 |

读 `strategy_state_daily` / `position_daily` / `trade_ledger` / `strategy_nav` / `strategy_event`。

> 例外：`router.py` 复用 `pipelines.build.ledger` 的只读聚合（summary/daily/segments），后续可下沉到 `domains/strategy/ledger_read.py`。
