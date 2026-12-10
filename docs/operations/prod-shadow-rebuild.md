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
- `fitted_daily_*`：默认由生产日度记录链维护；历史 qfq 修正时必须加 `--include-daily` 一起重建/导出。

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

导入后必须用同一份原始数据的 shadow 重算派生表（core 规则 v8，持久化标识 `core8-t1-v8`），再按上面的 `derived.sqlite` 流程导入；否则生产下一次增量链会把旧节点当成旧规则并触发全量重算。日常增量由收盘链的 `backfill_daily` 自动补 `raw_close`。

## qfq 复权修复（分红/折算）

`etf_daily.close` 是前复权移动序列；分红/折算后，除权日前全部历史都要重算。系统用 `etf_adjust_event`（仿射事件）记录，日链只对可信基准增量套用；全历史基准用 `repair_qfq.py` 在 shadow 修复。

```bash
# 1. 只读审计（本地/shadow）
../.venv/bin/python scripts/repair_qfq.py audit \
  --db /tmp/pentad-shadow/home/dailyscope.db --scope scoring --report /tmp/qfq-audit.json

# 2. 全历史修复（只在本地/shadow，拒绝生产路径）
../.venv/bin/python scripts/repair_qfq.py repair \
  --db /tmp/pentad-shadow/home/dailyscope.db --scope scoring --yes
../.venv/bin/python scripts/repair_qfq.py verify --db /tmp/pentad-shadow/home/dailyscope.db

# 3. 导出 L1 qfq/事件/状态，导入生产（备份+事务+只更新已存在行）
../.venv/bin/python scripts/import_qfq_repair.py export \
  --db /tmp/pentad-shadow/home/dailyscope.db --out /tmp/qfq_repair.sqlite
scp /tmp/qfq_repair.sqlite root@47.93.237.127:/tmp/qfq_repair.sqlite
ssh root@47.93.237.127 'cd /root/pentad/backend && DAILYSCOPE_HOME=/root/pentad-data \
  ../.venv/bin/python scripts/import_qfq_repair.py import --source /tmp/qfq_repair.sqlite --yes'

# 4. 用修复后的 shadow 重算派生表（包含日度记录）
../.venv/bin/python scripts/prod_shadow.py rebuild --include-daily
../.venv/bin/python scripts/prod_shadow.py export --include-daily
../.venv/bin/python scripts/prod_shadow.py import --include-daily --yes
```

验收：512700 11-27/11-30/12-01 qfq = 1.588/1.567/1.574，11-30 收益约 -1.3%、12-01 约 +0.45%；`etf_adjust_event.applied_at` 非空；`app_meta.qfq_revision` 已更新；top5/top3 与修复前基线一致或差异已解释；生产 journal 无 traceback。全量修复影响历史 NAV/回测，必须整段 shadow 重建后导入派生表，不能只改一根 K 线。

## 注意

- 导入期间生产服务可以继续响应读请求，但会短暂持有写锁；建议避开 18:30/00:20/22:30 刷新链。
- 全量计算只在本地/临时大实例执行，生产永远只跑增量链。
- 生产原始 ETF 数据不要用本地库覆盖；本地可能缺少新上市 ETF。`raw_close` 导入只补新列，不覆盖其它行情。
