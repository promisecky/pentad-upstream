# Refactor Phase 3：读模型覆盖与前端拆包

## 1. 影响面评估

- **读模型**：`api_read_model` 统一使用 `app_meta.data_revision`；overview / compare / 单策略 ledger / 单策略 nodes 共用同一 revision。
- **新增缓存**：`/api/strategies/{id}/ledger`（约 7MB）与 `/api/strategies/{id}/nodes`（约 0.7–1MB）按策略 + 区间读穿；每个策略最多保留 20 个区间。
- **运维**：新增 `POST /api/architecture/read-model/clear?prefix=...`，只清可重建缓存；`/architecture` 增加「清空读模型缓存」按钮。
- **前端**：`App.tsx` 与 `StrategyExecution` 使用 `React.lazy` + `Suspense`，页面和交易/对比面板按需加载；初始入口不再打包含所有图表。
- **数据/策略语义**：无改动；cached payload 与实时构建逐字节一致。

## 2. 验收标准

- [x] overview / compare / ledger / nodes 使用同一个 `data_revision`；bump 后所有缓存失效。
- [x] ledger / nodes 第一次构建、第二次命中，冷热响应逐字节一致。
- [x] 清理前缀只删除对应读模型，事实/账本不动；全量清理也只影响 `api_read_model`。
- [x] 架构 spec 覆盖新缓存的 API 读写与清理接口，`test_architecture` 通过。
- [x] 前端路由/面板拆包后 lint/build 通过，入口 chunk 明显小于原 2.58MB 单包。
- [x] 全量 `ruff` / `pytest` 通过。

## 3. 回退版本

- baseline commit：`8801eda`（Phase 2）。
- 回退：`git revert <phase3-commit>`。
- DB：仅使用已有 `api_read_model` / `app_meta`，无 schema 迁移；回退后旧缓存行可忽略。
- 前端：恢复 eager imports 即可；无数据迁移。

## 4. 实施与验收证据

- `read_model.py`：统一 `REVISION_KEY=data_revision`，新增 `ledger_key` / `nodes_key` / `get_or_build` / `clear_prefix`。
- `pages/strategy/router.py`：`_ledger_payload` / `_nodes_payload` 与缓存包装。
- `pages/architecture/router.py`：读模型清理接口；`Architecture.tsx` 增加按钮。
- `App.tsx` / `StrategyExecution.tsx`：`React.lazy` + `Suspense`。
- 本地实测：core ledger **0.56s → 0.11s**（7.46MB）；core nodes **0.14s → 0.010s**（0.71MB）；冷热逐字节一致。
- 结构测试：后端 **281 passed**；前端 `lint`/`build` 通过。
- 构建拆分为 `ThemedECharts`、`BacktestPanel`、`TradesPanel`、各页面等 chunk；入口 JS 从约 2.58MB 降到约 0.69MB（未压缩）。
- 生产（2026-12-05）：后端外科式补丁备份 `/root/pentad-backup-20261205-151208`；静态入口 `index-BH278yfR.js`。gzip 实测：core ledger 3.6s → 0.96s（504KB），core nodes 0.52s → 0.077s（83KB）；overview 0.068s；architecture 0.034s。

## 5. 已知边界

- ledger 命中后仍要序列化并传输约 7MB；服务端不再重算，但网络/前端解析成本仍在。后续可做字段裁剪或分页。
- compare 仍按区间整包返回；gzip 后约 0.16–0.5MB。
- `/macro/overview` 继续使用自身 60 秒内存缓存，未迁入 `api_read_model`。
- 事实层合并/删除（`fitted_*`、override、core/gated legacy NAV）仍未做：会改变策略语义，必须单独回测与验收。
