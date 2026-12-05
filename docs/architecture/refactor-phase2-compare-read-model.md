# Refactor Phase 2：compare 读模型与移除 IndexedDB

## 1. 影响面评估

- **后端**：`services/read_model.py` 增加 compare key、`compare_revision`、`bump_read_models`、区间裁剪；`pages/strategy/router.py` 将 compare 拆为缓存包装 + `_compare_payload`；`/compare/meta` 改为只读 `app_meta`。
- **数据**：继续使用 `api_read_model` / `app_meta`，无 schema 变更；缓存按 `start/end` 分 key，同一 revision 最多保留 20 个区间。
- **失效**：`strategy_ledger.rebuild` 调用 `bump_read_models`，同时更新 overview/compare revision 并清空旧缓存；旧缓存可重建。
- **API**：`/compare` 响应形状不变；重复区间从全量重算变为读模型命中。`/compare/meta` 字段不变，revision 来源改为 `app_meta`。
- **前端**：删除 `src/lib/compareCache.ts`；`useStrategyCompare` 直接请求 `/compare`，React Query 内存缓存 5 分钟；`BacktestPanel` 移除 IndexedDB 缓存标签/清除按钮。浏览器里旧 `pentad-cache` 数据库不再被读写，可由浏览器清理。
- **页面**：`/strategy/backtest`；无策略语义变更。

## 2. 验收标准

- [x] compare 首次构建后第二次命中读模型，不再调用 `_compare_payload`。
- [x] 冷/热响应逐字节一致；bump revision 后重建，响应仍一致。
- [x] revision 由 `strategy_ledger.rebuild` 统一 bump，overview/compare 同步失效。
- [x] 同一 revision 下 compare 区间最多保留 20 个，超出的旧区间被裁剪。
- [x] `/compare/meta` 只读 `app_meta` 一行，不再读 DB/WAL mtime 或全表计数。
- [x] 前端不再引用 IndexedDB；lint/build 通过。
- [x] 全量 `ruff`、`pytest` 通过。

## 3. 回退版本

- baseline commit：`1734731`（Phase 1）。
- 回退：`git revert <phase2-commit>`。
- DB：无需迁移；`api_read_model` / `app_meta` 保留，回退后旧路径不再使用它们。
- 前端：恢复 `compareCache.ts` 与 BacktestPanel 缓存 UI（均在 baseline 中）。

## 4. 实施与验收证据

- `read_model`：`compare_key`、`compare_revision`、`prune`、`bump_read_models`；bump 时清空旧读模型。
- `compare`：缓存包装 + `_compare_payload`；`/compare/meta` 读 `app_meta`。
- 前端：`fetchStrategyCompare` 直接请求；删除 `compareCache.ts` 及缓存 UI。
- 本地实测（`start=2023-12-05`）：冷构建 0.31s → 命中 0.019s，payload 997,457B；冷/热逐字节一致；bump 后重建 0.28s，仍一致。
- 测试：`tests/test_read_model.py` 覆盖 compare 命中、失效、区间裁剪、revision 双 bump；`tests/test_strategy_api.py` 更新 compare/meta 契约。
- 全量：后端 **278 passed**；前端 `lint`/`build` 通过。

## 5. 已知边界

- 读模型仍在请求时读穿；链结束后没有主动预热 compare。命中后仍需把 1–4MB JSON 传给浏览器（gzip 后更小），但服务器不再重算。
- 浏览器旧 IndexedDB 数据不会自动删除；代码已不再读取，可在浏览器站点数据中清理。
- compare 缓存只按区间字符串区分，不按用户/租户隔离；系统为单用户部署。
- 未改 `/strategies/{id}/ledger`、`/macro/overview` 等其余重接口；它们仍在下一阶段评估。
