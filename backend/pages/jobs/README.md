# Jobs（`/jobs`、`/schedules`）

| 文件 | 功能 |
|---|---|
| `router.py` | `/api/data/*`：触发回填、一键准备、任务状态、调度视图 |
| `runner.py` | 后台任务执行器（线程、进度、单实例） |
| `readiness.py` | `/api/dataset/*` 数据就绪度 |
| `../legacy/dailypick/admin.py` | 旧 `/api/dailypick/rebuild`、`/status` 等写入口 |

任务实现由 `pipelines/` 提供；页面只负责触发和状态。
