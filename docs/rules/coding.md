# 编码规范

## Python

- Python 3.9；`from __future__ import annotations`。
- ruff line-length 120；不使用 py3.10 `X | None` 的运行时注解（FastAPI 端点用 `Optional` + noqa）。
- 领域模型用 dataclass/Enum；I/O 与规则分离。
- 时间统一 `YYYY-MM-DD` 字符串存储；计算层用 `pd.Timestamp`。
- 禁止未使用 import/变量；不要静默吞异常。

## TypeScript / React

- strict；禁止未使用变量。
- API 类型放 `api/types`；请求放 `api/client.ts`；React Query 放 `hooks/`。
- 复用 `fmtSignedPct`、`returnColor` 等格式化函数，避免单位不一致。
- 表格列必须显示单位/百分比；空值明确显示 `—`。
- 组件切换/展开状态必须可测试；不要用重复的局部策略切换控件。

## 禁止

- 把静态 JSON 当生产事实源。
- 在页面里重算策略/收益。
- 只改展示字段、不改后端语义。
- 把临时调试数据、硬编码“最新日期”提交。
- 未经测试就声称完成。
