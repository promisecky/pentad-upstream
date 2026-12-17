/** 今日数据：盘中广度/沪深300 + 进攻/防御实时排名的按日快照（只读事实）。 */

import type { CoreFactor, DefenseScoreParts } from './rankings';

export interface TodayMarketPoint {
  ts: string;
  time: string;
  breadth60: number | null;
  up_ratio_ma10: number | null;
  above: number;
  below: number;
  valid: number;
  up: number;
  down: number;
  flat: number;
  median_pct: number | null;
  hs300_price: number | null;
  hs300_pct: number | null;
  hs300_vol20?: number | null;
  theme_share_growth20?: number | null;
}

export interface TodayMarket {
  trade_date: string;
  as_of: string | null;
  quote_as_of: string | null;
  live: boolean;
  breadth60: number | null;
  up_ratio_ma10: number | null;
  above: number;
  below: number;
  valid: number;
  missing: number;
  up: number;
  down: number;
  flat: number;
  median_pct: number | null;
  hs300: { price: number | null; pct: number | null } | null;
  /** 沪深300 20日已实现年化波动率（盘中估算 / 收盘正式事实）。 */
  hs300_vol20?: number | null;
  /** 行业/主题 ETF 20日规模加权份额增长率原始事实。 */
  theme_share_growth20?: number | null;
  points: TodayMarketPoint[];
  is_previous?: boolean;
  threshold?: number | null;
  sampling_active?: boolean;
  is_trading?: boolean;
  next_sample_at_ms?: number | null;
  last_sample_at_ms?: number | null;
  sample_interval_sec?: number;
}

export interface TodayQuote {
  price: number | null;
  pct: number | null;
  time: string | null;
}

/** 排名快照行：进攻带六因子/阶段，防御带五项因子/相关性。 */
export interface TodayRankingRow {
  code: string;
  name?: string | null;
  theme?: string | null;
  stage?: string | null;
  stage_text?: string | null;
  last_bar?: string | null;
  last_close?: number | null;
  last_pct?: number | null;
  bars?: number;
  rank?: number | null;
  attack_rank?: number | null;
  attack_score?: number | null;
  score?: number | null;
  core_factors?: CoreFactor[] | null;
  reason_text?: string | null;
  prev_rank?: number | null;
  quote?: TodayQuote | null;
  score_parts?: DefenseScoreParts | null;
  down_capture?: number | null;
  down_excess?: number | null;
  beta?: number | null;
  vol?: number | null;
  dd120?: number | null;
  amount_yi?: number | null;
  corr_max?: number | null;
  corr_with?: string | null;
  selected?: boolean;
  held?: boolean;
  held_weight?: number | null;
  status?: string | null;
  status_kind?: string | null;
}

export interface TodayRankingPayload {
  trade_date: string;
  as_of?: string | null;
  live?: boolean | null;
  scored?: number | null;
  prev_rank_available?: boolean | null;
  corr_cap?: number | null;
  liquidity_cutoff_yi?: number | null;
  rows: TodayRankingRow[];
}

export interface TodayPreviewPosition {
  code: string;
  name?: string | null;
  sleeve?: string | null;
  weight: number;
  weight_start?: number | null;
  contribution?: number | null;
  close?: number | null;
  price_date?: string | null;
  entry_date?: string | null;
  day_return?: number | null;
  stale?: boolean | null;
}

export interface TodayPreviewTrade {
  seq: number;
  code: string;
  name?: string | null;
  action: string;
  prev_weight: number;
  target_weight: number;
  delta_weight: number;
  price?: number | null;
  price_date?: string | null;
  stale?: boolean | null;
  reason?: string | null;
  reason_text?: string | null;
  day_return?: number | null;
}

export type AllweatherPriceMode = 'intraday' | 'close' | 'mixed' | 'carried_close' | string;

export interface AllweatherWarning {
  code: string;
  text: string;
}

export interface AllweatherPnlRow {
  code: string;
  name?: string | null;
  sleeve?: string | null;
  weight_start: number;
  close_start?: number | null;
  close_end?: number | null;
  day_return: number;
  contribution: number;
  stale?: boolean | null;
}

export interface TodayAllweatherPreview {
  status?: string | null;
  engine_rule_version?: string | null;
  date?: string | null;
  previous_state_date?: string | null;
  facts_mode?: string | null;
  macro_source?: string | null;
  ranking_source?: string | null;
  ranking_date?: string | null;
  state_before?: string | null;
  state?: string | null;
  regime?: string | null;
  is_due?: boolean | null;
  days_since_rebalance?: number | null;
  is_rebalance?: boolean | null;
  reason?: string | null;
  reason_text?: string | null;
  nav_start?: number | null;
  nav?: number | null;
  day_return?: number | null;
  contribution_sum?: number | null;
  cash_weight_start?: number | null;
  cash_weight?: number | null;
  overlay_exposure_start?: number | null;
  overlay_exposure?: number | null;
  overlay_vol20?: number | null;
  theme_risk_multiplier?: number | null;
  turnover?: number | null;
  last_rebalance_date?: string | null;
  last_rebalance_date_start?: string | null;
  trade_count?: number | null;
  data_status?: string | null;
  data_note?: string | null;
  warnings?: AllweatherWarning[];
  skipped?: Array<{ code: string; name?: string | null }>;
  quote_as_of?: string | null;
  price_mode?: AllweatherPriceMode | null;
  pnl?: AllweatherPnlRow[];
  positions?: TodayPreviewPosition[];
  trades?: TodayPreviewTrade[];
  generated_at?: string | null;
}

export interface TodayDaySlot {
  phase: string;
  status: string;
  event_status?: string | null;
  snapshot_at: string;
  finalized_at?: string | null;
  settled_at?: string | null;
  last_error?: string | null;
}

export interface TodayOfficial {
  date: string;
  state_before: string;
  state: string;
  regime?: string | null;
  reason: string;
  reason_text?: string | null;
  is_due?: boolean | null;
  is_rebalance?: boolean | null;
  last_rebalance_date?: string | null;
  days_since_rebalance?: number | null;
  nav_start?: number | null;
  nav: number;
  day_return?: number | null;
  contribution_sum?: number | null;
  cash_weight_start?: number | null;
  cash_weight?: number | null;
  overlay_exposure_start?: number | null;
  overlay_exposure?: number | null;
  overlay_vol20?: number | null;
  theme_risk_multiplier?: number | null;
  positions_count?: number | null;
  turnover?: number | null;
  data_status?: string | null;
  data_note?: string | null;
  created_at?: string | null;
  warnings?: AllweatherWarning[];
  pnl?: AllweatherPnlRow[];
  positions?: TodayPreviewPosition[];
  trades?: TodayPreviewTrade[];
}

export interface TodaySnapshot<T> {
  trade_date: string;
  snapshot_at: string;
  payload: T;
  generated_at: string;
}

export type TodaySession = 'pre_open' | 'open' | 'lunch' | 'closed' | 'non_trading';
export type TodayMode = 'settled' | 'intraday' | 'pending_settlement' | 'carried';

/** 今日页时间状态：server 时间、交易时段、正式日与快照日。 */
export interface TodayStatus {
  server_now: string;
  today: string;
  is_trading_day: boolean;
  session: TodaySession;
  mode: TodayMode;
  official_date: string | null;
  data_date: string | null;
  snapshot_date: string | null;
  snapshot_at: string | null;
  settlement_pending: boolean;
  sampling_active: boolean;
  is_trading: boolean;
  next_sample_at_ms: number | null;
  sample_interval_sec: number | null;
  ranking_interval_sec: number;
  retention_days: number;
}

export interface TodayMacroSection {
  source: 'intraday' | 'settled' | 'carried' | 'missing' | string;
  as_of: string | null;
  data: TodayMarket;
}

export interface TodayRankingsSection {
  source: 'intraday' | 'settled' | 'mixed' | 'missing' | string;
  as_of: string | null;
  official_date: string | null;
  is_rebalance_day?: boolean;
  next_rebalance_date?: string | null;
  trading_days_to_rebalance?: number | null;
  attack: TodaySnapshot<TodayRankingPayload> | null;
  defense: TodaySnapshot<TodayRankingPayload> | null;
}

export interface TodayStrategySection {
  mode: 'preview' | 'official';
  source: string;
  as_of: string | null;
  is_rebalance_day?: boolean;
  next_rebalance_date?: string | null;
  trading_days_to_rebalance?: number | null;
  data: TodayAllweatherPreview | TodayOfficial | null;
}

export interface TodayOfficialSection {
  source: 'official';
  as_of: string | null;
  is_rebalance_day?: boolean;
  next_rebalance_date?: string | null;
  trading_days_to_rebalance?: number | null;
  data: TodayOfficial | null;
}

export type TodayRebalanceMode =
  | 'official_today'
  | 'simulated_today'
  | 'planned_today'
  | 'latest_official'
  | 'empty';

export type TodayRebalanceWindowPhase =
  | 'not_rebalance_day'
  | 'pre_window'
  | 'execution_window'
  | 'closed_waiting'
  | 'settled';

export type TodayRebalanceKind = 'scheduled' | 'defense_switch' | 'immediate' | null;

export interface TodayRebalanceWindow {
  phase: TodayRebalanceWindowPhase;
  start: string;
  end: string;
}

export interface TodayRebalanceTrade {
  seq: number;
  code: string;
  name?: string | null;
  action: string;
  prev_weight: number;
  target_weight: number;
  delta_weight: number;
  price?: number | null;
  price_date?: string | null;
  stale?: boolean | null;
  reason?: string | null;
  reason_text?: string | null;
  day_return?: number | null;
}

export interface TodayRebalancePosition {
  code: string;
  name?: string | null;
  sleeve?: string | null;
  weight: number;
  close?: number | null;
  price_date?: string | null;
  stale?: boolean | null;
  entry_date?: string | null;
  day_return?: number | null;
}

export interface TodayRebalanceData {
  mode: TodayRebalanceMode;
  date: string | null;
  is_today: boolean;
  is_due: boolean;
  is_rebalance: boolean;
  rebalance_kind: TodayRebalanceKind;
  reason: string | null;
  reason_text: string | null;
  state_before: string | null;
  state: string | null;
  regime: string | null;
  nav: number | null;
  day_return: number | null;
  contribution_sum: number | null;
  cash_weight_start: number | null;
  cash_weight: number | null;
  turnover: number | null;
  trade_count: number;
  trades: TodayRebalanceTrade[];
  positions: TodayRebalancePosition[];
  pnl: AllweatherPnlRow[];
  warnings: AllweatherWarning[];
  window: TodayRebalanceWindow;
}

export interface TodayRebalanceSection {
  source: 'official' | 'preview' | 'calendar' | 'none';
  as_of: string | null;
  server_now: string;
  data: TodayRebalanceData;
  is_rebalance_day: boolean;
  next_rebalance_date: string | null;
  trading_days_to_rebalance: number | null;
}

export interface TodaySegmentPoint {
  close_start: number;
  close_end: number;
  return: number;
}

/** 最近调仓日 → 最近交易日的只读区间统计。 */
export interface TodaySegment {
  mode: 'current' | 'closed' | 'missing' | string;
  start_date: string | null;
  end_date: string | null;
  trading_days: number;
  is_rebalance_day: boolean;
  portfolio_return: number | null;
  portfolio_nav_start: number | null;
  portfolio_nav_end: number | null;
  by_code: Record<string, TodaySegmentPoint>;
  warnings?: string[];
}

export interface TodayPayload {
  today?: string | null;
  trade_date: string;
  dates?: {
    data_date: string;
    preview_date?: string | null;
    official_date?: string | null;
  } | null;
  market: TodayMarket;
  rankings: {
    attack: TodaySnapshot<TodayRankingPayload> | null;
    defense: TodaySnapshot<TodayRankingPayload> | null;
  };
  allweather?: TodayAllweatherPreview | null;
  day_slot?: TodayDaySlot | null;
  official?: TodayOfficial | null;
  cadence: { ranking_sec: number };
  retention_days: number;
  snapshots: Record<string, string[]>;
}
