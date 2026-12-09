# Pipelines（后台数据生产）

页面不写事实表；所有后台写入在 `pipelines/`。

- `refresh/`：收盘/份额/late 链与调度器。
- `fetch/`：ETF 清单、日历、日K、份额、指数、折算甄别。
- `build/`：core 节点、防御 live、策略实体、日度账本/NAV、宏观事实、legacy 日度记录。
- `startup/`：空库一键准备与 seed 快照。
- `transfer/`：生产 shadow 导出/导入（脚本入口在 `scripts/`）。
