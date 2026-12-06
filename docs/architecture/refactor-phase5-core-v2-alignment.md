# Refactor Phase 5：core v3 排名口径与生产对齐

## 1. 结论

生产与本地原始策略不一致，不是生产数据更充分，而是生产运行未合并的 `core8-t1-excl-v3`，本地 main 仍是 `core8-t1-v1`。用户确认以生产防御排除口径为准，并在本地升级为 `core8-t1-excl-v3`：防御排名先算，core 候选先剔除防御排名，再在剩余池重算六因子截面分/排名。

v2 的排除口径是**防御当日排名的全部 ETF**（`factor_defense_daily` / `defense.build_at().ranking`，不含国债），不是防御策略实际持有的 3 只权益。v3 进一步要求：先算防御排名，再把防御 ETF 从 core 候选池剔除，**在剩余池重算六因子截面分和连续排名**，最后走 buffer15。生产 `2026-12-03`：

- 防御排名 51 只；
- `fitted_core_summary.excluded_json` 51 只；
- 两者集合完全一致。

因此生产当前已经满足“排除防御排名全部 ETF”；本地 v1 之前完全没有排除，才是 Today 持仓不一致的原因。

## 2. 本地合入内容

- `ops/core_backfill.py`：`RULE_VERSION=core8-t1-excl-v3`，防御排名先计算；core 候选先剔除防御排名，再在剩余池重算六因子截面分/排名，然后 buffer15；触发日强换；增量重算按合并决策续接。
- `services/scoring/core/data.py`：`score_signal(exclude=...)` 在候选池层面剔除后再做截面评分；`screen/live` 也在剩余池重算核心分。
- `services/scoring/core/store.py`：`fitted_core_summary.excluded_json/exclusion_basis`、`fitted_core_pick.excluded`、`fitted_core_override*` 表与读写。
- `services/scoring/core/decisions.py`：节点 + 防御强换合并决策，供今天/账本/同步共用。
- `ops/defense_plan.py`：防御状态机纯决策链，`candidate_codes` 提供全量防御排名排除集。
- `services/scoring/core/rebalance.py`：`rebalance_excluding`、`forced_exchange`。
- `ops/strategy_sync.py`：core/gated 按合并决策写状态/持仓/交易，含 `decision_kind`。
- `ops/ledger_nav.py` + `ops/strategy_ledger.py`：三策略官方 NAV 改为日度账本持仓复利；账本决策改用 `core_decisions` 合并节点/override，防御触发日强换写 sell/buy（`reason=defense_exclusion`）。
- `services/strategy_store.py`：`decision_kind` 列兼容迁移。

## 3. 验收

- `tests/test_core_defense_exclusion.py`（11 项）覆盖：
  - `test_node_excludes_whole_pool_not_just_basket`：候选池比实际 3 只持仓更宽时，节点排除全集；
  - 触发日强换、恢复节点不排除、T-1 份额时点纪律、幂等。
- 全量后端：**292 passed**。
- 本地重建后 `2026-12-03` core 目标与生产完全一致：
  `560150 / 510800 / 563700 / 515650 / 159355`，`day_return=0.005472`；v3 排名连续，159355 的节点排名由 22 → 13。
- 生产已重建 `core8-t1-excl-v3` 并重启；screen/live 使用剩余池评分，原始排名表不再含防御 ETF。
- 原始策略排名列表（`TodayPanel`）按 `defense_excluded` / live `excluded` 过滤：防御排名 ETF 不再出现在原始排名表；当前持仓行仍保留（即使不在评分池）。
- 本地 `excluded_json` 50 只，生产 51 只：差异来自本地少一只 `512880` 的防御排名数据（本地 ETF 1879 vs 生产 1886），不是排除逻辑差异；刷新本地数据后应收敛。

## 4. 边界

- v3 会改变核心分的截面基准（防御 ETF 不再参与 z-score），因此 `core8_rank`/`core_score` 与 v2 不同；目标持仓以重建结果为准。

- 生产此前已经在用 v2 全排名排除；本次把 v3「剔除后重算排名」同步到生产并重建。
- 三策略 NAV 现在都来自账本；Backtest/Compare 的旧 attribution 曲线不再作为官方输出，仅保留历史审计。
- 生产仍有大量未合并 WIP（calendar、defense_live 等）；本次只合入 core v3 排名/排除 + 账本 NAV，不做全量 WIP 覆盖。

## 5. v4：core 流动性门槛

用户决定：防御已经用最新成交额 0.5 亿硬门槛剔除弱流动性标的，core 没有理由再把同类标的纳入候选。因此 core 候选池与防御共用同一门槛（`profile.LIQUIDITY_MIN_AMOUNT_YI = 0.5`，按信号日最新一根 `amount_yi`）：

- `features.is_candidate/select_candidates` 增加 `min_amount_yi`，默认 0.5 亿；`None` 表示关闭流动性检查。
- `core_data.score_signal(..., min_amount_yi=...)` 透传；正式评分默认 0.5 亿。
- `ops/core_backfill.py` 的 `full_scored`（只用于给旧持仓补卖出明细）传 `min_amount_yi=None`，保证跌破门槛的旧持仓仍写出 sell 行；正式 `scored`/目标仍走 0.5 亿门槛。
- `RULE_VERSION = core8-t1-excl-v4`；screen `PAYLOAD_VERSION=9`，漏斗新增 `liquidity` 一级。
- 回归测试：`test_core_candidate_requires_latest_liquidity`、`test_node_keeps_sell_row_when_holding_drops_below_liquidity`。

本地 2026-12-03 重建：评分池 202 只；旧目标 `560150/510800/563700/515650/159355` 当日最新成交额均 <0.5 亿（0.038/0.019/0.019/0.314/0.101），新目标为 `159582/561980/159516/562590/159558`。这是一次会改变历史 core 选股与回测的策略口径变更，生产必须在影子库全量重算后只导入派生表。

## 6. v5：core 改为截面相对流动性

v4 的固定 0.5 亿是绝对尺度。578 个节点里有 140 个候选不足 5 只，2016 年中位候选数只有 1 只；这是早期 ETF 市场成交量整体偏低造成的，不是标的本身不可交易。

用户决定：core 改用**同日 AUM 候选池成交额中位数**（`features.select_core_candidates`，偶数个取较低一侧中位数），防御仍保留 0.5 亿绝对硬门槛。

- `select_core_candidates`：AUM/A股/类型达标后，保留最新成交额 ≥ 当日候选池中位数（且 >0）的名字。
- `core_data.score_signal(..., relative_liquidity=True)` 默认走相对口径；卖出补行用 `relative_liquidity=False, min_amount_yi=None`。
- `rebalance` 修复：候选池少于 buffer 时，不在池内的持仓也必须卖出（此前 `rank.get(c, len(ranked))` 会误留）。
- `RULE_VERSION = core8-t1-excl-v5`；screen `PAYLOAD_VERSION=10`，`liquidity` 一级改为“成交额 ≥当日中位数”。

历史对比（AUM≥2亿、A股、信号日最新成交额）：

- 固定 0.5 亿：2016/2017/2018 中位候选数 1/3/5，140/578 个节点不足 5 只；
- 截面中位数：2016/2017/2018 中位候选数 7/13/19，**没有任何节点少于 5 只**；2026 年 337 vs 307，当下流动性要求基本不放松。

v5 仍是一次全历史选股变更，生产同样走影子库全量重算 + 派生表导入，不在 1C2G 上直接跑。

## 7. v6：防御流动性改为截面中位数

v5 把 core 的流动性改成截面中位数，但防御仍是固定 0.5 亿。用户资金约 25 万，防御权益单只约 3.3 万，0.5 亿门槛隐含的是几千万级子仓位；固定 0.05 亿仍是拍出来的数。

v6 改为动态口径：

- 单只流动性：20 日成交额中位数（不用触发日单日成交额，避免放量日高估退出能力）。
- 当日门槛：通过 `down_capture < 1`、`beta < 1` 的防御候选池中，20 日中位数的**截面中位数**；偶数个取较低一侧。
- 容量下限：25 万、3 天退出、10% 参与、50% 压力折扣推导约 0.0022 亿；实际取 0.005 亿（约 2 倍安全缓冲）。
- `defense.build_at` 返回 `liquidity_cutoff_yi`，页面可直接看到当天门槛。
- `RULE_VERSION = core8-t1-excl-v6`（防御排名变化会改变 core 排除集）；screen `PAYLOAD_VERSION=11`。

回测（2018 起，防御引擎逐日）：

- 固定 0.5 亿：4.72x / MDD -21.7%，候选中位 23；
- 固定 0.05 亿：4.51x / -22.1%，候选 97；
- 动态中位数（20 日中位数，无容量下限）：4.78x / -21.7%，候选 97，门槛中位约 0.044 亿（0.0001–0.12）；
- 动态中位数 + 0.005 亿容量下限：4.53x / -21.7%，候选 97，门槛 0.005–0.12 亿；
- 下四分位：3.97x / -22.1%，候选 145，质量明显下降。

0.05 亿之所以接近拐点，是因为它近似等于防御候选池的截面中位数（历史中位约 0.044 亿）。v6 把这个数改为每天动态计算，只保留一个与 25 万资金相关的容量下限。

## 8. v7：core 与防御独立

v6 把防御排名扩到候选中位约 97 只后，仍然让 core“排除整个防御排名”，导致防御活跃期 core 被挤掉大量候选：v6 core 2018 以来从 v5 的 3.07x 降到 2.50x，最大回撤 -34.0% → -36.7%。

用户决定：**进攻策略在熊市不再排除防御标的，两个策略独立计算。**

- `ops/core_backfill.py`：`RULE_VERSION=core8-t1-v7`；不再走 `defense_plan.walk`、不再写 `fitted_core_override`、不再在防御触发日强换；每个 5 日节点只用自己的相对流动性候选和 buffer15。
- `pages/daily/screen/rank.py` / `live/preview.py`：`defense_excluded` 恒为空；core 排名/候选不再被防御排名过滤。
- 前端 Today 原始排名不再用防御 ranking 过滤；防御排名只服务防御卡片。
- 防御策略保持 v6 动态流动性；防御“常态 core”仍是防御策略的定义，不构成对 core 的排除。
- screen `PAYLOAD_VERSION=12`；`fitted_core_*` 需要全量重建，历史 override 表清空。

预期：core 回到 v5 附近或更好；防御 v6 的选股改善保留，但防御正常期的净值会跟随新的 core。生产仍走影子库/本地全量计算 + 派生表导入。
