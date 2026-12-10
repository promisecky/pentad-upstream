import type { CoreFactor } from './daily';

/** 漏斗一级: count 为该级剩余标的数, 相邻两级之差即被剔除数。 */
export interface DailyScreenStage {
  key: string;
  label: string;
  criteria: string;
  count: number;
}

/** 行内携带的实时行情快照(现价/涨跌幅/行情时间)。 */
export interface LiveQuote {
  price: number | null;
  pct: number | null;
  time: string | null;
}

export interface DailyScreenRow {
  code: string;
  name: string | null;
  fund_type: string | null;
  theme: string | null;
  /** 该标的最深到达的一级: non_equity/hk/no_bar/short_history/bad_data/no_shares/small_aum/low_liquidity/core_pool/core_hold */
  stage: string;
  stage_text: string;
  last_bar: string | null;
  /** 最近一根日K的收盘价/涨跌幅；收盘快照用它，盘中优先用 quote。 */
  last_close?: number | null;
  last_pct?: number | null;
  bars: number;
  /** 综合分排名(仅在评分池内), null 表示未到评分级。 */
  rank: number | null;
  /** 进攻策略固定符号公式的截面名次与分数(与「多因子分」不是同一个公式)。 */
  attack_rank: number | null;
  attack_score: number | null;
  /** 所属换仓节点日收盘价: 「节点涨跌」的统一基准(信号日当天即节点日时等于当日收盘)。 */
  node_close?: number | null;
  /** 该标的前一交易日的进攻策略排名；实时/收盘排名都用它展示「昨日 → 今日」变化。 */
  prev_rank?: number | null;
  /** 策略分 6 因子拆解(仅在评分池内)。 */
  core_factors: CoreFactor[] | null;
  reason_text: string | null;
  /** 实时行情(仅实时排名): 时间戳非当日则为 null, 避免把昨日收盘当现价。 */
  quote?: LiveQuote | null;
}

/** 下一节点预估：后端按缓冲带规则算好，前端不再自己从排名拼买卖。 */
export interface ScreenPreviewMove {
  code: string;
  name?: string | null;
  extra?: string | null;
}

export interface ScreenPreview {
  buy: ScreenPreviewMove[];
  sell: ScreenPreviewMove[];
  note?: string | null;
}

export interface DailyScreen {
  signal_date: string;
  available: boolean;
  reason: string | null;
  min_aum_yi: number;
  funnel: DailyScreenStage[];
  baseline_note: string;
  core_codes: string[];
  /** 当日防御排名全部 ETF；前端进攻排名列表据此隐藏。 */
  defense_excluded?: string[];
  baseline_codes: string[];
  scored: number;
  preview?: ScreenPreview;
  /** 昨日排名快照是否可用；true 时 prev_rank 为空表示昨日未入池。 */
  prev_rank_available?: boolean;
  rows: DailyScreenRow[];
}

/** 进攻策略缓冲带: 一个换仓节点上的持仓/卖出/评分榜。 */
export interface DailyCorePick {
  code: string;
  name: string | null;
  core_rank: number;
  core_score: number;
  held: boolean;
  /** hold=继续持有 / buy=本次买入 / sell=本次卖出 / rank=前20但未持有 */
  action: 'hold' | 'buy' | 'sell' | 'rank';
  /** 换仓节点日收盘价: 持仓期涨跌幅基准。 */
  node_close?: number | null;
  /** 换仓当日的 6 因子拆解; 旧节点重算前为 null。 */
  factors: CoreFactor[] | null;
}

export interface DailyCoreNode {
  signal_date: string;
  /** 下一次换仓日; null 表示已到日历尾部。 */
  next_rebalance: string | null;
  generated_at: string | null;
  rule_version: string;
  scored: number;
  min_aum_yi: number;
  /** 请求的那一天: 间隔期内节点会早于它, 持仓按上一节点延续。 */
  requested_date: string;
  holdings: DailyCorePick[];
  sells: DailyCorePick[];
  ranked: DailyCorePick[];
  counts: { hold: number; buy: number; sell: number };
  held_codes: string[];
}

/** 换仓节点列表行: 一次换仓的持仓、动作计数与持有到下一节点的等权收益。 */
export interface DailyNodeRow {
  signal_date: string;
  next_rebalance: string | null;
  generated_at: string | null;
  rule_version: string;
  scored: number;
  holdings: { code: string; name: string | null; core_rank: number }[];
  counts: { hold: number; buy: number; sell: number };
  /** 信号日收盘 → 下一节点收盘的等权收益; 尚未结算为 null。 */
  return: number | null;
  /** 同一节点评分前 10 名等权、收盘→收盘的区间收益, 不含成本; 缺价或未结算为 null。 */
  top10_return: number | null;
  /** 沪深300 同区间的指数涨跌; 指数尚未发布或未结算为 null。 */
  hs300_return: number | null;
}

/** 节点明细里的标的: 只多了成交价与区间收益, 其余字段与节点持仓同源。 */
export interface DailyNodePick extends DailyCorePick {
  theme: string | null;
  /** 节点日收盘价(信号日收盘, 所有标的都有)。 */
  price: number | null;
  /** 实际入场价: 决策日收盘; 非持仓为 null。 */
  entry_price: number | null;
  /** 实际买入日: 决策节点日; 非持仓为 null。 */
  entry_date: string | null;
  /** 持仓的出场价: 下一节点收盘。 */
  next_price: number | null;
  /** 实际卖出日: 下一节点收盘; 非持仓为 null。 */
  exit_date: string | null;
  /** 卖出时点: close=决策日收盘卖; open 仅为旧数据兼容。 */
  sell_at: 'close' | 'open' | null;
  return: number | null;
  /** 最新节点尚未结算时的盯市价/日期；已结算节点为 null。 */
  mark_price: number | null;
  mark_date: string | null;
  /** 节点收盘→下一节点收盘的标的自身收益；未持仓的上榜标的也计算，供轮动分析。 */
  period_return: number | null;
  /** 节点收盘价 / 区间终点收盘价；卖出补行按决策日收盘记，区间收益为 0。 */
  end_price: number | null;
  end_date: string | null;
  /** 节点日同口径排名（卖出补行可能为空：已不在防御剔除后的评分池）。 */
  rank_start: number | null;
  /** 下一节点排名；不在下一节点前 20/持仓/卖出名单时为空。 */
  rank_end: number | null;
  /** rank_start - rank_end，正数表示名次上升。 */
  rank_delta: number | null;
  /** in=仍在名单; out=跌出前20; excluded=下一节点被防御剔除; sold=本次已卖出; ongoing=还没有下一节点。 */
  rank_status: 'in' | 'out' | 'excluded' | 'sold' | 'ongoing';
}

/** 一段节点的策略净值：start/end 是账本净值，不是归一化收益。 */
export interface NodeNavPeriod {
  start: number | null;
  end: number | null;
  start_date: string | null;
  end_date: string | null;
  return: number | null;
}

export interface DailyNodeNav {
  start_date: string;
  end_date: string | null;
  core: NodeNavPeriod;
  gated: NodeNavPeriod;
  defense: NodeNavPeriod;
  hs300: NodeNavPeriod;
  top10_return: number | null;
}

export interface DailyNodeDetail {
  signal_date: string;
  next_rebalance: string | null;
  generated_at: string | null;
  rule_version: string;
  /** 周中防御强换没有“评分池”口径；常规节点为候选池数量。 */
  scored: number | null;
  min_aum_yi: number | null;
  /** true=周中防御强换（defense_exclusion），false/缺省=5 日节点。 */
  override?: boolean;
  reason?: string | null;
  holdings: DailyNodePick[];
  sells: DailyNodePick[];
  ranked: DailyNodePick[];
  counts: { hold: number; buy: number; sell: number };
  return: number | null;
  top10_return: number | null;
  hs300: NodeNavPeriod;
  nav: DailyNodeNav;
  /** 下一个真正落库的节点日；还没有下一节点时为空。 */
  rank_end_date: string | null;
  /** 最新节点按最新收盘盯市；as_of 为盯市日，ongoing=true 表示还没有下一节点。 */
  as_of: string | null;
  ongoing: boolean;
}

/** 持仓区间: 连续持有的节点合并为一段, exit 为首次缺席的节点日。 */
export interface DailyHoldingSpell {
  code: string;
  name: string | null;
  theme: string | null;
  entry: string;
  exit: string | null;
  nodes: number;
  entry_rank: number;
  last_rank: number;
  holding: boolean;
  return: number | null;
  entry_price: number | null;
  exit_price: number | null;
}
