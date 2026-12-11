import type { KlinePeriod, MacdState } from './etf';

/** 策略分单个因子: 原始值 → 当日全市场截面分位([-1,1]) → 权重 → 贡献。 */
export interface CoreFactor {
  key: string;
  label: string;
  /** pct=百分比 / num=纯数值 / days=天数 */
  kind: 'pct' | 'num' | 'days';
  value: number | null;
  /** 惩罚行没有截面分位与权重(不是加权项), 命中才出现。 */
  z: number | null;
  weight: number | null;
  contrib: number;
}

export interface PickReason {
  flags: string[];
  signals: string[];
  r5: number | null;
  r20: number | null;
  r60: number | null;
  r120: number | null;
  r250: number | null;
  vol20: number | null;
  vol60: number | null;
  dd60: number | null;
  dd20: number | null;
  mdd60: number | null;
  dist_52w_high: number | null;
  dist_52w_low: number | null;
  vol_ratio_5_20: number | null;
  amount_yi_5d: number | null;
  amount_yi_20d: number | null;
  turnover_5d: number | null;
  turnover_20d: number | null;
  shrink_pullback: boolean;
  ma20_dev: number | null;
  ma60_dev: number | null;
  ma120_dev: number | null;
  ma20_slope_5: number | null;
  ma60_slope_20: number | null;
  up_ratio_20: number | null;
  up_ratio_60: number | null;
  downside_vol20: number | null;
  sharpe_20: number | null;
  sharpe_60: number | null;
  /** 进攻策略持仓会带: 节点上的 进攻策略截面名次与分数。 */
  attack_rank?: number | null;
  attack_score?: number | null;
  /** 策略分 6 因子拆解; 仅日度策略记录带。 */
  core_factors?: CoreFactor[] | null;
  rank_r5: number | null;
  rank_r20: number | null;
  rank_r60: number | null;
  rank_r250: number | null;
  rank_vol20: number | null;
  rank_flow_5d: number | null;
  rank_dist_52w_high: number | null;
  excess_r5: number | null;
  excess_r20: number | null;
  excess_r60: number | null;
  beta60: number | null;
  corr60: number | null;
  alpha60: number | null;
  theme_count: number | null;
  theme_median_r20: number | null;
  theme_rank_r20: number | null;
  theme_excess_r20: number | null;
  shares_yi: number | null;
  shares_raw: number | null;
  flow_5d: number | null;
  flow_5d_raw: number | null;
  flow_suspect: boolean;
  share_split_5d: number;
  aum_yi: number | null;
  core_score: number | null;
  trend_score: number | null;
  macd_states: Record<KlinePeriod, MacdState | null> | null;
  baseline_score: number;
}

export interface DailyPick {
  signal_date: string;
  /** core=信号日有效的 进攻策略持仓 / baseline=综合分前10。 */
  bucket: 'baseline' | 'core';
  pick_rank: number;
  code: string;
  name: string | null;
  theme: string | null;
  fund_type: string | null;
  baseline_score: number;
  reason_text: string;
  reason: PickReason;
  next_return: number | null;
}

export interface EvalBlock {
  n?: number;
  mean?: number;
  median?: number;
  hit_rate?: number;
}

export interface PickEvaluation {
  skipped?: string;
  warning?: string;
  next_signal?: string;
  universe?: EvalBlock;
  baseline_top10?: EvalBlock;
  core_holdings?: EvalBlock;
  rank_ic_baseline?: number;
}

/** 日度复盘: 进攻策略缓冲带持仓逐日跟踪(节点间延续), 次日收盘结算; 基线前10 作对照锚。 */
export interface DailyRow {
  signal_date: string;
  next_signal: string | null;
  scored: number | null;
  universe_mean: number | null;
  universe_hit: number | null;
  baseline_mean: number | null;
  baseline_hit: number | null;
  core_mean: number | null;
  core_hit: number | null;
  rank_ic: number | null;
}

export interface DailyDetail {
  signal_date: string;
  next_signal: string | null;
  generated_at: string;
  rule_version: string;
  codes_with_bar: number;
  codes_with_enough_history: number;
  scored: number;
  min_aum_yi: number;
  shares_available: number;
  universe_mean: number | null;
  universe_median: number | null;
  universe_hit: number | null;
  baseline_mean: number | null;
  baseline_hit: number | null;
  core_mean: number | null;
  core_hit: number | null;
  rank_ic: number | null;
  evaluation: PickEvaluation;
  index_returns: Record<string, number>;
  picks: { core: DailyPick[]; baseline: DailyPick[] };
}

/** 历史走势 tooltip: 当日新买入的 进攻策略持仓与份额变化(原始口径, 亿份)。 */
export interface DailyBuyFlow {
  code: string;
  name: string | null;
  shares_yi: number | null;
  /** 较前一交易日的份额变化; 前日无数据为 null。 */
  delta_yi: number | null;
  /** 5 日份额变化比例(评分复权口径)。 */
  flow_5d: number | null;
  /** 5 日内发生折算时为 1, 份额跳变不代表真实申赎。 */
  share_split_5d: number;
}

export interface DailyHolding {
  code: string;
  name: string | null;
  /** 首次买入该持仓的节点日期; 节点间延续时保持不变。 */
  entry_date: string;
  rank: number | null;
}

export interface DailyCumulative {
  signal_date: string;
  next_signal: string | null;
  core: number | null;
  baseline: number | null;
  universe: number | null;
  hs300: number | null;
  /** 年线开关: 信号日沪深300 收盘 > MA250 为 above, 未热身为 null(按空仓)。 */
  gate: 'above' | 'below' | null;
  /** 仅年线上承受当日 进攻策略收益后的累计净值(空仓段沿用最后净值画平线)。 */
  gated: number | null;
  /** 当日新买入的 进攻策略持仓; 非换仓节点为空数组。 */
  buys?: DailyBuyFlow[];
  /** 是否为 5 日换仓节点(节点间持仓不变)。 */
  node?: boolean;
  /** 当前时点延续的 5 只持仓及各自买入节点。 */
  holdings?: DailyHolding[];
}

export interface DailyOverallBlock {
  mean: number | null;
  cumulative: number | null;
  positive: number | null;
}

export interface DailyOverall {
  days: number;
  core: DailyOverallBlock;
  baseline: DailyOverallBlock;
  universe: DailyOverallBlock;
  hs300: DailyOverallBlock;
  rank_ic_mean: number | null;
  rank_ic_positive_days: number | null;
  /** 进攻策略持仓相邻交易日平均换手(1 - 交集/较大桶长), 只在换仓节点跳升。 */
  turnover_avg: number | null;
  /** 年线开关: 窗口内站上/跌破 MA250 的交易日数(未热身不计入)。 */
  gate_on_days: number | null;
  gate_off_days: number | null;
  /** 仅年线上承受当日 进攻策略收益的复利累计。 */
  gated_cumulative: number | null;
}

export interface DailyAttribution {
  days: DailyRow[];
  cumulative: DailyCumulative[];
  overall: DailyOverall;
}


export interface DefensePick {
  code: string;
  name: string | null;
  theme: string;
  weight: number;
  score: number;
  corr_max: number;
  corr_with?: string | null;
  down_capture: number;
  down_excess: number;
  beta: number;
  vol: number;
  dd120: number;
  amount_yi: number;
  ma60_ok?: boolean;
}

export interface DefenseScoreParts {
  down_capture: number;
  down_excess: number;
  beta: number;
  vol: number;
  dd120: number;
}

export interface DefenseCandidate {
  rank: number;
  code: string;
  name: string | null;
  theme: string;
  score: number;
  /** 前一交易日防御排名；用于「昨日 → 今日」排名变化。 */
  prev_rank?: number | null;
  corr_with?: string | null;
  score_parts?: DefenseScoreParts;
  last_pct?: number | null;
  down_capture: number;
  down_excess: number;
  beta: number;
  vol: number;
  dd120: number;
  amount_yi: number;
  corr_max: number;
  selected: boolean;
  status: string;
  /** 状态的机器可读分类：selected / ma60_below / top3_full / corr / candidate。 */
  status_kind?: 'selected' | 'ma60_below' | 'top3_full' | 'corr' | 'candidate' | string;
  ma60_ok?: boolean;
}

export interface DefenseBasket {
  as_of: string | null;
  risk: boolean;
  breadth60: number | null;
  hs300_below_ma250: boolean;
  threshold: number;
  entry: string;
  exit: string;
  corr_cap: number;
  equity_weight: number;
  treasury: { code: string; name: string; weight: number };
  picks: DefensePick[];
  candidate_count: number;
  /** v6 动态流动性门槛（亿）：防御候选池 20 日成交额中位数。 */
  liquidity_cutoff_yi?: number | null;
  ma60_filter?: boolean;
  ma60_above?: number;
  ranking: DefenseCandidate[];
  /** 昨日排名快照是否可用；true 时 prev_rank 为空表示昨日未入池。 */
  prev_rank_available?: boolean;
  /** 本轮换仓清单：盘中实时 diff，15:00 后锁定，账本落库后 phase=booked。 */
  round?: DefenseRound | null;
  note: string;
  reason?: string;
}

/** 本轮清单行：weight 是组合口径目标权重；卖出行 weight 为空、用 prev_weight。 */
export interface DefenseRoundItem {
  code: string;
  name?: string | null;
  weight?: number | null;
  prev_weight?: number | null;
  target_weight?: number | null;
}

/** 今日防御本轮换仓：目标篮子 vs 账本持仓；账本落库后由节点动作接管。 */
export interface DefenseRound {
  trade_date: string;
  data_as_of?: string | null;
  phase: 'intraday' | 'close' | 'booked';
  /** true=正常期当天风险成立（收盘触发防御）；false=防御中的节点再平衡。 */
  trigger?: boolean;
  hold: DefenseRoundItem[];
  buy: DefenseRoundItem[];
  sell: DefenseRoundItem[];
  trim: DefenseRoundItem[];
}


/** 今日总览里的防御摘要：不含全量 ranking，完整排名走 /api/dailypick/defense。 */
export type DefensePreview = Omit<DefenseBasket, 'ranking'>;


export interface DefenseHistoryPoint {
  date: string;
  breadth60: number;
  risk: boolean;
  active?: boolean;
}

export interface DefenseHistory {
  points: DefenseHistoryPoint[];
}


export interface StrategyHolding {
  code: string;
  name: string | null;
  entry_date: string;
  weight: number;
  down_capture?: number;
  down_excess?: number;
  beta?: number;
  vol?: number;
  dd120?: number;
  amount_yi?: number;
  score?: number;
}

export interface StrategyNode {
  date: string;
  gate: boolean;
  risk: boolean;
  defense_active?: boolean;
  trigger?: string | null;
  core: StrategyHolding[];
  gated: StrategyHolding[];
  defense: StrategyHolding[];
  core_return?: number | null;
  gated_return?: number | null;
  defense_return?: number | null;
  return_end?: string | null;
}

export interface StrategyHoldings {
  nodes: StrategyNode[];
}

export interface StrategyEntityState {
  strategy_id: string;
  date: string;
  state: 'normal' | 'cash' | 'defense';
  reason: string | null;
  node_date: string | null;
  /** 日度账本：该状态由哪一天的决策生效。 */
  decision_date?: string | null;
  /** node=5日节点; defense_exclusion=周中防御强换。 */
  decision_kind?: string | null;
  source?: string;
}

export interface StrategyAction {
  code: string;
  label: string;
  state: 'normal' | 'cash' | 'defense' | null;
  risk: boolean;
  as_of: string | null;
  next_check: string | null;
  next_node: string | null;
  position_date: string | null;
  decision_date: string | null;
}

export interface StrategyEntityHolding {
  code: string;
  name: string | null;
  weight: number;
  entry_date: string | null;
  effective_date: string | null;
  signal_date: string;
  /** 买入节点当日的排名；防御 active 用防御分排名。 */
  node_rank?: number | null;
  down_capture?: number | null;
  down_excess?: number | null;
  beta?: number | null;
  vol?: number | null;
  dd120?: number | null;
  amount_yi?: number | null;
  score?: number | null;
  /** 防御节点：本段区间收益（节点收盘 → 下一节点/触发日收盘）。 */
  node_return?: number | null;
  entry_price?: number | null;
  exit_price?: number | null;
  exit_date?: string | null;
  /** 持有中节点的最新盯市价/日期；已结算节点为空。 */
  mark_price?: number | null;
  mark_date?: string | null;
  /** 本节点动作：新买入 / 继续持有。 */
  action?: 'hold' | 'buy' | 'sell' | 'rank';
  ma60_ok?: boolean | null;
  corr_max?: number | null;
  selected?: boolean | null;
  selection_status?: string | null;
  hard_floor_pass?: boolean | null;
}

export interface StrategyEntityNode {
  signal_date: string;
  state: StrategyEntityState | null;
  next_node?: string | null;
  ongoing?: boolean;
  return: number | null;
  return_end?: string | null;
  /** 本段开始/结束时的账本净值；现金节点也保留净值。 */
  nav_start?: number | null;
  nav_end?: number | null;
  top10_return?: number | null;
  hs300_return?: number | null;
  holdings: StrategyEntityHolding[];
  counts?: { hold: number; buy: number; sell: number };
}

export interface StrategyEntityNodes {
  strategy_id: string;
  nodes: StrategyEntityNode[];
}

export interface StrategyEntityNavPoint {
  date: string;
  nav: number;
  daily_return: number | null;
  drawdown: number | null;
}

export interface StrategyEntityNav {
  strategy_id: string;
  points: StrategyEntityNavPoint[];
  stats: { days: number; cumulative: number | null; max_drawdown: number | null };
}

export interface StrategyEntityEvent {
  strategy_id: string;
  event_date: string;
  event_type: 'defense_trigger' | 'defense_recover' | 'gate_cash' | 'gate_reopen' | string;
  from_state: string | null;
  to_state: string | null;
  node_date: string | null;
  reason: string | null;
  return?: number | null;
  return_end?: string | null;
  /** 防御触发日收盘/下一节点收盘的账本净值。 */
  nav_start?: number | null;
  nav_end?: number | null;
  /** 触发日宏观条件；用于明细卡片秒开，不必等历史防御篮子重算。 */
  breadth60?: number | null;
  breadth_threshold?: number | null;
  hs300_below_ma250?: boolean | null;
  risk_condition?: boolean | null;
  candidate_count?: number | null;
  ma60_above?: number | null;
  top10_return?: number | null;
  hs300_return?: number | null;
}

export interface StrategyPlanItem {
  code: string;
  name?: string | null;
  weight?: number | null;
  /** 卖出前的实际权重；sell 行 weight 为空时用它。 */
  prev_weight?: number | null;
  target_weight?: number | null;
  price?: number | null;
  /** 换仓日该标的自身的涨跌（不是策略持有收益）。 */
  day_return?: number | null;
  core_rank?: number | null;
  today_rank?: number | null;
  core_score?: number | null;
}

/** 最近节点的持有/买入/卖出动作；pending=账本尚未推进到该节点。 */
export interface StrategyPlan {
  node_date: string;
  trade_date: string;
  /** 换仓后新持仓开始生效的交易日（下一交易日开盘）。 */
  effective_date?: string | null;
  state_node: string | null;
  pending: boolean;
  hold: StrategyPlanItem[];
  buy: StrategyPlanItem[];
  sell: StrategyPlanItem[];
  /** 保留但调整权重（防御反波动权重常见），不是新买入/清仓。 */
  trim?: StrategyPlanItem[];
}

export interface StrategyTodayHolding extends StrategyEntityHolding {
  last_price: number | null;
  day_return: number | null;
  /** 该持仓今日对策略收益的贡献；同一分母，各项之和等于策略 day_return。 */
  day_contribution?: number | null;
  node_return: number | null;
  entry_return?: number | null;
}

export interface StrategyEntityToday {
  strategy_id: string;
  as_of: string;
  /** true=收益按当日现价估算；官方净值和 as_of 仍截至最后收盘。 */
  live?: boolean;
  state: StrategyEntityState;
  /** 最新策略节点（收盘后目标的口径）；state.node_date 是当日仍在生效的旧节点。 */
  latest_node?: string | null;
  plan?: StrategyPlan | null;
  /** 收盘后账本持仓（下一交易日的目标）；排名卡/操作卡用。 */
  holdings: StrategyTodayHolding[];
  /** as_of 正是今天时：当日盘中持仓（收盘调仓前），今日收益/贡献以它为准。 */
  today_holdings?: StrategyTodayHolding[] | null;
  today_day_return?: number | null;
  today_node_return?: number | null;
  day_return: number | null;
  node_return: number | null;
  /** 本段收益起点：最近决策节点收盘。 */
  segment_start?: string | null;
  /** 起点后已运行的交易日数；0 表示决策日收盘建仓。 */
  segment_days?: number | null;
  latest_nav: { date: string; nav: number } | null;
  nav_as_of?: string | null;
  action?: StrategyAction;
}

/** 日度账本：每日持仓 + 原子成交。 */
export interface StrategyLedgerPosition {
  code: string;
  name?: string | null;
  weight: number;
  entry_date: string | null;
  signal_date?: string | null;
  source?: string;
}

export interface StrategyLedgerTrade {
  trade_date: string;
  signal_date: string;
  code: string;
  name?: string | null;
  action: 'buy' | 'sell';
  prev_weight: number | null;
  target_weight: number | null;
  delta_weight: number | null;
  price: number | null;
  /** open=次日开盘成交，close=决策日收盘成交。 */
  timing?: 'open' | 'close';
  reason: string | null;
  source: string;
}

export interface StrategyLedgerDay {
  date: string;
  state: 'normal' | 'cash' | 'defense' | null;
  state_reason: string | null;
  decision_date: string | null;
  node_date: string | null;
  nav_day_return: number | null;
  /** 收盘后持仓：当前账户实际余额。 */
  positions: StrategyLedgerPosition[];
  /** 开盘成交后、收盘成交前持仓：解释当天涨跌由哪些标的造成。 */
  positions_start: StrategyLedgerPosition[];
  trades: StrategyLedgerTrade[];
}

export interface StrategyLedgerSegment {
  decision_date: string;
  start: string;
  end: string;
  ongoing: boolean;
  state: 'normal' | 'cash' | 'defense';
  reason: string | null;
  node_date: string | null;
  return: number | null;
  return_end: string | null;
  holdings: StrategyLedgerPosition[];
  end_holdings: StrategyLedgerPosition[];
  trades: StrategyLedgerTrade[];
  trade_count: number;
  buy_count: number;
  sell_count: number;
  turnover: number;
}

export interface StrategyLedger {
  strategy_id: StrategyIdKey;
  as_of: string | null;
  days: StrategyLedgerDay[];
  segments: StrategyLedgerSegment[];
}

export interface StrategyHoldingPnl {
  code: string;
  name?: string | null;
  /** 持有期间每日权重的均值。 */
  weight: number;
  /** 实际参与计算的有效持有天数。 */
  days: number;
  status: 'held' | 'bought' | 'sold' | 'bought_sold';
  start_date: string | null;
  start_price: number | null;
  end_date: string | null;
  end_price: number | null;
  return: number | null;
  contribution: number | null;
}

export interface StrategyPeriodCell {
  key: string;
  label: string;
  start: string;
  end: string;
  state_start: 'normal' | 'cash' | 'defense' | null;
  state_end: 'normal' | 'cash' | 'defense' | null;
  state_changes: Array<{
    date: string;
    state: 'normal' | 'cash' | 'defense';
    reason: string | null;
    decision_date: string | null;
  }>;
  return: number | null;
  holdings_start: StrategyLedgerPosition[];
  holdings_end: StrategyLedgerPosition[];
  /** 周/月内触碰过的每只标的的区间收益与近似贡献。 */
  holdings_pnl: StrategyHoldingPnl[];
  /** 持仓贡献合计（近似）与官方净值的差异。 */
  contribution_sum: number;
  contribution_gap: number | null;
  trades: StrategyLedgerTrade[];
  trade_count: number;
  buy_count: number;
  sell_count: number;
  turnover: number;
}

export interface StrategyLedgerSummary {
  group: 'week' | 'month';
  as_of: string | null;
  /** 区间内的周期总数；periods 是当前页。 */
  total: number;
  periods: Array<{
    key: string;
    label: string;
    start: string;
    end: string;
    strategies: Partial<Record<StrategyIdKey, StrategyPeriodCell>>;
  }>;
}

/** 三策略今日总览: /api/strategies/overview。 */
export interface StrategyOverviewMacro {
  signal_date: string;
  hs300_close: number | null;
  hs300_ma250: number | null;
  hs300_below_ma250: number;
  breadth60: number | null;
  breadth_threshold: number;
  risk_condition: number;
  generated_at?: string | null;
}

export type StrategyIdKey = 'core' | 'gated' | 'defense';

export interface StrategyOverview {
  as_of: string;
  macro: StrategyOverviewMacro | null;
  latest_node: string | null;
  next_node: string | null;
  strategies: Record<StrategyIdKey, StrategyEntityToday>;
  defense_preview: DefensePreview | null;
  /** 任一策略使用当日现价估算收益时为 true；官方 as_of 不变。 */
  live?: boolean;
  /** 行情是否仍在交易时段；live 为 true 时用于区分盘中估算/收盘待结算。 */
  is_trading?: boolean;
  /** 估算所用现价快照时间（YYYY-MM-DD HH:MM:SS）。 */
  quote_as_of?: string | null;
  /** 服务端请求时刻；倒计时以此校准，避免浏览器时钟/时区漂移。 */
  server_now_ms?: number;
  trading_day?: boolean;
  /** 交易日且处于连续竞价时段（与 is_trading 的“行情叠加”语义区分）。 */
  market_open?: boolean;
  /** 上一交易日收盘后、下一交易日 09:30 前：页面继续展示上一交易日的持仓/收益。 */
  preopen?: boolean;
  /** 下一换仓节点决策收盘（节点日 15:00 +08:00）的 epoch 毫秒。 */
  next_node_at_ms?: number | null;
  /** 最新节点之后已运行的交易日数，0=节点日；用于周期进度条。 */
  node_cycle_day?: number | null;
  node_cycle_length?: number;
}

/** 三策略回测对比: /api/strategies/compare。数组均对齐 dates。 */
export interface StrategyCompareStats {
  days: number;
  cumulative: number | null;
  max_drawdown: number | null;
}

export interface StrategyCompareHolding {
  code: string;
  weight: number;
  pct: number | null;
  /** 防御持仓在最近防御节点的选择指标；其他策略为空。 */
  score?: number | null;
  down_capture?: number | null;
  beta?: number | null;
  vol?: number | null;
  corr_max?: number | null;
}

export interface StrategyCompareDay {
  date: string;
  state: 'normal' | 'cash' | 'defense' | null;
  state_reason: string | null;
  node_date: string | null;
  /** 策略净值在该日的日收益（官方口径）。 */
  nav_day_return: number | null;
  /** 按当日持仓与 etf_daily 收盘价重算的组合日收益。 */
  day_return: number | null;
  holdings: StrategyCompareHolding[];
}

export interface StrategyCompareMacro {
  date: string;
  hs300_close: number | null;
  hs300_ma250: number | null;
  hs300_below_ma250: boolean;
  breadth60: number | null;
  breadth_threshold: number;
  risk_condition: boolean;
}

export interface StrategyCompareSeries {
  strategy_id: StrategyIdKey;
  nav: Array<number | null>;
  drawdown: Array<number | null>;
  stats: StrategyCompareStats;
  state?: StrategyEntityState | null;
  events: StrategyEntityEvent[];
  days: StrategyCompareDay[];
}

export interface StrategyCompareBenchmark {
  code: string;
  nav: Array<number | null>;
  stats: StrategyCompareStats;
}

export interface StrategyCompare {
  dates: string[];
  as_of: string | null;
  macro: Array<StrategyCompareMacro | null>;
  names: Record<string, string>;
  strategies: StrategyCompareSeries[];
  benchmark: StrategyCompareBenchmark;
}

export interface StrategyEntityTrade {
  strategy_id: string;
  signal_date: string;
  trade_date: string | null;
  code: string;
  name: string | null;
  action: 'buy' | 'sell' | 'hold';
  weight: number | null;
  price: number | null;
  reason: string | null;
}
