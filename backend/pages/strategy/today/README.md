# Strategy / Today（`/strategy/today`）

| 文件/目录 | 功能 |
|---|---|
| `router.py` | `/api/strategies/overview`、definitions、macro/latest |
| `dailypick.py` | `/api/dailypick` 只读：days、screen、live、defense、core |
| `live/` | 盘中预演：context（现价合成）、preview（预演）、rows（全量排名） |
| `screen/` | 收盘筛选漏斗与快照：rank、store、cache |
| `../common.py` | 名称补齐、区间收益、节点排名等共享读取 |

读 `strategy_*`、`fact_macro_*`、`fitted_core_*`；不写事实表。
