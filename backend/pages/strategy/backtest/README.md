# Strategy / Backtest（`/strategy/backtest`）

`router.py` 提供 `/api/strategies/compare` 与 `/compare/meta`：三策略 + 沪深300 的同轴 NAV、回撤、宏观背景和每日持仓。

读 `strategy_nav`、`strategy_state_daily`、`fact_macro_daily`；结果缓存在 `api_read_model`。
