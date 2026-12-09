# Domains（跨页面共享领域内核）

准入：被 2+ 页面或管线使用，或是一张表的唯一读写入口。

| 目录 | 内容 |
|---|---|
| `contracts.py` | 策略参数与共享契约 |
| `marketdata/` | L1 行情：`sources/`（网络）、`repositories/`（SQL）、`kline/`（周月/MACD/状态） |
| `scoring/` | 特征、core 评分、换仓网格、描述子、入选理由 |
| `strategy/` | 纯状态机、执行引擎、日度账本、防御篮子选择器、`strategy_*` store |
| `macro/` | 宏观事实快照与盘中广度 |
| `facts/store.py` | L2 事实表（macro/breadth/factor）读写 |
| `shared/` | db、cache、clock、config |
