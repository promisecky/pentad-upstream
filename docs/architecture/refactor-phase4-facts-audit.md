# Refactor Phase 4：事实层重复审计与合并边界

## 1. 结论

事实层**不做破坏性合并**。当前看似的“重复表”实际分属三种语义，直接合并会改变策略结果：

1. **节点决策**（`strategy_state/holding/trade`）vs **日度账本**（`strategy_state_daily/position_daily/trade_ledger`）：前者是“决策日想做什么”，后者是“每天收盘后实际持有什么”。二者不是重复。
2. **core/gated legacy `strategy_nav`** vs **日度账本复利**：execution 口径不同（legacy 买入按次日开盘，账本按决策日收盘同时买卖），不能互相覆盖。
3. **`factor_core_daily`** 是迁移对账基线，当前没有 API/页面读取；保留只读兼容，不删除历史。

## 2. 量化对账（本地库，2015-01-05 起）

用日度账本持仓 × 每日收盘价复利，与官方 `strategy_nav` 的区间累计对比：

| 策略 | 账本复利 | `strategy_nav` | 差异 |
|---|---:|---:|---:|
| core | +655.92% | +629.58% | +26.34pp |
| gated | +281.66% | +514.78% | -233.12pp |
| defense | +830.68% | +829.79% | +0.89pp |

gated 的差异尤其大：年线 gate 的节点决策与每日 MA250 复利不是同一执行口径。把 `strategy_nav` 改成账本复利会改变 Backtest/Compare 的历史结论，必须单独回测、明确版本并取得确认，不能在“重构”里静默切换。

## 3. 已完成的去重（不改变语义）

- `api_read_model` 统一缓存 overview / compare / 单策略 ledger / 单策略 nodes；
- `fitted_daily_screen`、`strategy_ledger_period` 保持物化读模型；
- `factor_core_daily` 标记 `role=legacy`，`replacement`/`overlaps` 写入架构页；
- 删除前端 IndexedDB compare 缓存，内存缓存交给 React Query。

## 4. 仍保留的重复与原因

| 表/字段 | 状态 | 原因 |
|---|---|---|
| `fitted_core_summary/pick` | fact，节点真源 | core_backfill 仍以其为节点输入 |
| `strategy_state/holding/trade` | read_model | 节点解释/交易计划，不能由日度账本反推 |
| `strategy_nav` | read_model，legacy 口径 | core/gated 历史回测与账本执行不同 |
| `factor_core_daily` | legacy | 迁移对账基线，暂无读方 |
| `fitted_core_override*` | 生产 WIP 专用 | 主分支未合并，不能在此删除 |
| `strategy_ledger_period` | read_model | 周/月物化，可由日度账本重建 |

## 5. 后续若要真正统一 NAV

必须先做一次独立策略变更：
1. 明确选定的成交口径（决策日收盘 vs 次日开盘）；
2. 对 core/gated/defense 全部重算净值并做区间/回撤/换手对比；
3. 记录版本与生效日，Backtest/Compare 明确标注新口径；
4. 保留旧 `strategy_nav` 作为历史对照，不能静默覆盖。

在此之前，事实层只做角色标注、读模型物化和兼容，不做删除/合并。


## 6. 2026-12-05 决策更新

用户确认以生产 `core8-t1-excl-v2` 为准。此后本地 main 已合入 v2：
- 防御活跃时，core 节点先剔除**当日防御排名全部 ETF**（不只是 3 只持仓），再走 buffer15；
- 防御触发日强换池内持仓；恢复节点不排除上一池；
- 三策略 `strategy_nav` 改为从日度账本持仓复利（`ops/ledger_nav.py`），不再使用 attribution legacy NAV。

因此本文第 2 节的对账数字仅保留为“改口径前”的历史审计，不再代表当前 API 输出。
