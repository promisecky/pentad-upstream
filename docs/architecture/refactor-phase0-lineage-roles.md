# Refactor Phase 0：数据架构角色与重复标注

## 1. 影响面评估

- **代码**：`backend/services/architecture.py`（新增表元数据）、`backend/tests/test_architecture.py`、`frontend/src/api/types/architecture.ts`、`frontend/src/pages/Architecture.tsx`。
- **数据**：无 schema 变更、无表读写、无迁移；只新增 API 字段。
- **API/页面**：`/api/architecture` 新增 `role/canonical/overlaps/replacement/planned_merge`；仅 `/architecture` 使用，其他页面不受影响。
- **定时器/链路**：无改动。
- **时间语义/策略**：无改动；不触碰 `signal_date`、节点、账本或回测。
- **兼容性**：新增字段为 additive；前端类型同步更新。

## 2. 验收标准

- [x] 32 张表全部有合法 `role: raw|fact|read_model|legacy`。
- [x] `canonical` / `overlaps` / `replacement` 引用真实表。
- [x] `read_model` 表都有生产者（可重建）；`legacy` 表都有 `replacement`。
- [x] 覆盖率测试保持全绿：SQLite 实际表、页面路由、API 引用、链路读写表。
- [x] 前端 `lint` + `build` 通过；架构页能显示角色统计、角色筛选、重复/规范来源。
- [x] 现有 API/页面行为不变。

## 3. 回退版本

- baseline commit：`13481d0`（数据架构页 MVP）。
- 回退：`git revert <phase0-commit>`；无 DB/数据迁移，无需 DB 备份。
- 本阶段不部署生产；生产回退不适用。

## 4. 实施与验收证据

- 角色统计：raw 7、fact 15、read_model 9、legacy 1。
- 典型标注：
  - `strategy_holding` → read_model；canonical `fitted_core_pick`；overlaps `fitted_core_pick`、`fitted_core_override_pick`、`strategy_position_daily`。
  - `factor_core_daily` → legacy；replacement `fitted_daily_pick`。
  - `fact_macro_breadth` → read_model；canonical `fact_macro_daily`。
  - `fitted_core_override*` → fact；overlaps 节点表；planned_merge `core_decision`。
- 测试：`tests/test_architecture.py` 6 passed；完整后端 `pytest`、`ruff`、前端 `lint`/`build` 见交付记录。
- 页面：`/architecture` 显示「原始 7 / 事实 15 / 读模型 9 / 迁移 1」；全部表视图可按角色筛选；表详情显示规范来源、重叠表、替代表。

## 5. 未纳入本阶段

- 不合并任何表、不建读模型、不改 API 读写路径、不改前端 IndexedDB。
- 下一阶段（read-model pilot）需重新走本 SOP：影响面、验收标准、回退版本后再动工。
