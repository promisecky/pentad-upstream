# 核心实体（草案）

## L1 原始实体

### Etf
- `code`、`name`、`fund_type`、`list_date`、`track_index`
- 只描述标的身份；不包含评分/信号。

### EtfBar
- `date`、`code`、`open/high/low/close/volume`
- 日K以 `(date, code)` 唯一；收盘终值需要覆盖盘中快照。

### EtfShares
- `date`、`code`、`shares_yi`
- T+1 发布；与 `EtfBar` 分开，不把份额混入价格。

### ShareScaleEvent
- `code`、`date`、`ratio`、`method`（split/flow）
- 折算和真实申赎必须区分，否则防御/核心因子会误判。

### IndexBar
- `date`、`code`、`open/high/low/close/volume/amount_yi/...`
- 沪深300是宏观状态基准。

## L2 日度计算实体

### MacroState
```text
signal_date
hs300_close
hs300_ma250
hs300_below_ma250
breadth60
breadth_threshold
risk_condition   # breadth60 < 30 and below
```
- 唯一按交易日；所有策略共享。

### CoreFactorSnapshot
```text
signal_date, code
momentum, position, share_flow, volume, macd_cross, ...
core_score, core_rank
eligible, reason
```
- 六因子算法结果；节点/日度排名都从这里派生。

### DefenseFactorSnapshot
```text
signal_date, code
down_capture, down_excess, beta60, vol60, dd120, amount_yi
hard_floor_pass
defense_score
corr_max
selected, selection_status
```
- 硬底线、分数、相关性去重过程都要落库，不能只存最终 top3。

## L3 策略实体

### StrategyRanking
```text
strategy_id, as_of_date, frequency (daily|weekly)
rank, code, score, eligible_reason
```

### StrategyState
```text
strategy_id, date
state: normal | cash | defense
reason: macro/risk/defense
node_date
```

### StrategyHolding
```text
strategy_id, signal_date, effective_date, code
weight, entry_date, exit_date
```

### StrategyTrade
```text
strategy_id, signal_date, trade_date, code
action: buy | sell | hold
target_weight, price, reason
```

### StrategyNav
```text
strategy_id, date
nav, drawdown, daily_return
```

## 状态机

```text
core:
  每个节点：core top5

gated:
  MA250 上方：core top5
  MA250 下方：cash

defense:
  normal：core top5
  risk_day（breadth60<30 and below_ma250）：收盘触发，次日切 defense
  defense：锁到下一节点
  节点：risk 解除→core；risk 仍在→defense
  重新开仓后再次 risk→立即 defense
```
