# Refactor Phase 1：overview 读模型试点

## 1. 影响面评估

- **代码**：`data/store/database.py`（新增 `api_read_model`、`app_meta`）、`services/read_model.py`、`pages/strategy/router.py`（overview 拆分缓存包装）、`ops/strategy_ledger.py`（重建后 bump revision）、`services/architecture.py`（新表/链路/API 血缘）、`tests/test_read_model.py`、`tests/test_architecture.py`。
- **数据**：新增两张表，均为 additive，无旧表迁移；`api_read_model` 是可清空重建的读模型；`app_meta` 是计算层 revision 元信息。
- **API**：`GET /api/strategies/overview` 响应字段/形状不变；收盘后命中读模型，盘中实时路径不变（不缓存）。
- **页面**：`/strategy/today` 与 `/architecture`；前端无行为改动。
- **定时器/链路**：`strategy_ledger.rebuild` 完成后 bump `overview_revision`；链步骤不变。
- **时间语义/策略**：无改动；读模型只是 overview 响应的物化，不改变节点/账本/回测。

## 2. 验收标准

- [x] overview 首次请求生成读模型；第二次起命中，payload 字段与首次一致（除防御预览缓存状态）。
- [x] 盘中 `is_trading_time()` 为真时绕过读模型，走原实时预演路径。
- [x] `strategy_ledger.rebuild` / `read_model.bump_read_models` 后 revision 变化，overview 重新构建。
- [x] 清空 `api_read_model` 不影响任何事实/账本；下一次请求可重建。
- [x] 架构 spec 覆盖 `api_read_model` / `app_meta`，角色/生产者/读取 API 合法。
- [x] 全量 `ruff`、`pytest`、前端 `lint`/`build` 通过。
- [x] 本地实测：首次 14ms，命中 ~1ms（同一 payload 9,665B；此前无缓存构建约 70ms）。

## 3. 回退版本

- baseline commit：`7eff43e`（Phase 0）。
- 回退：`git revert <phase1-commit>`。
- DB：新增表为 additive；回退代码后表可保留不用，或执行
  `DROP TABLE api_read_model; DROP TABLE app_meta;`。无旧表数据迁移，无需 DB 备份。

## 4. 实施与验收证据

- `services/read_model.py`：`get/put/clear`、`bump_read_models`、`overview_revision`（只读 app_meta 一行）。
- `overview()`：非交易时段查读模型；miss 时 `_overview_payload` 构建并回填；交易时段直接实时构建。
- `strategy_ledger.rebuild` 末尾 bump revision。
- 测试：`tests/test_read_model.py` 覆盖命中、盘中不缓存、revision bump 失效、清空；`tests/test_architecture.py` 覆盖新表/链路。
- 本地接口：命中 ~1.2ms，payload 9,665B；冷构建 11ms，冷/热响应逐字节一致；bump revision 后重建 11ms，payload 仍一致。
- 全量：后端 275 passed，前端 `lint`/`build` 通过。

## 5. 已知边界

- 读模型是**读穿**（首次请求构建），尚未在链后主动预热；下一阶段可在 `refresh_chain` 结束后预热默认 overview。
- `overview_revision` 只由 `strategy_ledger.rebuild` bump；任何直接改事实表但不走账本重建的手工操作不会自动失效，应先清缓存或补 bump。
- 盘中实时路径不缓存，符合“实时是例外”的边界。
- 未动 `/compare`、`/screen`、`/ledger`；IndexedDB 也尚未移除。
