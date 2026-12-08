# 生产影子库全量重算

生产 ECS 只有 **1C2G**。禁止在生产直接运行：

```python
core_backfill.rebuild(conn, full=True)
strategy_sync.sync_all(conn)   # 全量
```

这类任务曾在生产占用约 **1.2GB RSS**，可用内存只剩约 100MB，接近打挂实例。

## 标准流程

```text
生产 SQLite 快照（只取原始数据）
  → 本地 shadow 目录用当前代码全量计算
  → 只导出本地计算出的派生表
  → 生产事务内替换派生表
  → 清空 API 读模型缓存
```

方向必须固定：**原始数据生产 → 本地，计算方法和派生数据本地 → 生产**。不要把生产快照里的派生表直接当成本地结果；`export` 会检查 `rebuild.json` 标记和本地 `RULE_VERSION`，没有先跑 `rebuild` 会拒绝导出。

脚本：`backend/scripts/prod_shadow.py`

### 1. 快照 + 全量计算 + 导出

```bash
cd backend
../.venv/bin/python scripts/prod_shadow.py snapshot
../.venv/bin/python scripts/prod_shadow.py rebuild
../.venv/bin/python scripts/prod_shadow.py export
```

默认工作目录 `/tmp/pentad-shadow/`：

- `home/dailyscope.db`：生产一致性快照；
- `derived.sqlite`：派生表导出（约 30MB）。

### 2. 导入生产

```bash
../.venv/bin/python scripts/prod_shadow.py import --yes
```

导入前会：

- 在生产创建 `pentad-data-backup-<时间>.db` 备份；
- 校验每张表列顺序与生产一致；
- 在 `BEGIN IMMEDIATE` 事务内删除/写入派生表；
- 调用 `read_model.bump_read_models` 清空 API 读模型缓存。

也可以一次执行：

```bash
../.venv/bin/python scripts/prod_shadow.py all --yes
```

## 导出表

```text
fact_macro_daily
factor_defense_daily
fitted_core_summary / fitted_core_pick
fitted_core_override / fitted_core_override_pick
strategy_state / holding / trade / event / nav / ranking
strategy_state_daily / position_daily / trade_ledger
strategy_ledger_period / strategy_ledger_period_meta
```

不导出：

- `etfs` / `etf_daily` / `etf_shares` / `index_daily`：生产原始数据是权威，且比本地更全；
- `api_read_model`：导入后由 API 重新读穿；
- `fitted_daily_*`：由生产日度记录链维护。

## raw_close 迁移

`etf_daily.raw_close`（未复权收盘）属于原始行情列，不在 `TABLES` 里。首次启用或大规模补历史时：

```bash
# 本地 shadow 导出（只含 code/date/raw_close）
cd backend
../.venv/bin/python scripts/import_raw_close.py export \
  --db /tmp/pentad-shadow/home/dailyscope.db --out /tmp/raw_close.sqlite

# 生产导入：只 UPDATE 已存在的 (code, date)，不新增/覆盖其它原始列
scp /tmp/raw_close.sqlite root@47.93.237.127:/tmp/raw_close.sqlite
ssh root@47.93.237.127 'cd /root/pentad/backend && DAILYSCOPE_HOME=/root/pentad-data \
  ../.venv/bin/python scripts/import_raw_close.py import --source /tmp/raw_close.sqlite --yes'
```

导入后必须用同一份原始数据的 shadow 重算派生表（core `RULE_VERSION` 已升到 `core8-t1-v8`），再按上面的 `derived.sqlite` 流程导入；否则生产下一次增量链会把旧节点当成旧规则并触发全量重算。日常增量由收盘链的 `backfill_daily` 自动补 `raw_close`。

## 注意

- 导入期间生产服务可以继续响应读请求，但会短暂持有写锁；建议避开 18:30/00:20/22:30 刷新链。
- 全量计算只在本地/临时大实例执行，生产永远只跑增量链。
- 生产原始 ETF 数据不要用本地库覆盖；本地可能缺少新上市 ETF。`raw_close` 导入只补新列，不覆盖其它行情。
