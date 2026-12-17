export type EtfCategoryValue =
  | 'industry_theme'
  | 'broad'
  | 'style'
  | 'cross_border'
  | 'bond'
  | 'other';

export interface EtfCategoryInfo {
  value: EtfCategoryValue;
  label: string;
  description: string;
}

export interface EtfCategoryRule {
  id: number;
  priority: number;
  field: 'name' | 'fund_type';
  match_type: 'contains' | 'equals';
  pattern: string;
  category: EtfCategoryValue;
  enabled: boolean;
  note: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface EtfCategoryRow {
  code: string;
  name: string;
  fund_type: string | null;
  status: 'active' | 'delisted';
  list_date: string | null;
  last_seen_at: string | null;
  delisted_at: string | null;
  category: EtfCategoryValue | null;
  category_label: string | null;
  source: 'bootstrap' | 'rule' | 'manual' | null;
  source_label: string | null;
  note: string | null;
  confirmed_at: string | null;
  updated_at: string | null;
  suggested_category: EtfCategoryValue;
  suggested_rule_id: number | null;
  suggested_pattern: string | null;
  suggested_note: string | null;
}

export interface EtfCategorySummary {
  total: number;
  active: number;
  delisted: number;
  confirmed: number;
  unmarked: number;
  unmarked_active: number;
  category_counts: Record<EtfCategoryValue, number>;
}

export interface EtfCategoriesResponse {
  summary: EtfCategorySummary;
  categories: EtfCategoryInfo[];
  rules: EtfCategoryRule[];
  rows: EtfCategoryRow[];
  total: number;
  page: number;
  page_size: number;
}

export interface EtfCategoriesQuery {
  state?: 'all' | 'unmarked' | 'confirmed';
  category?: EtfCategoryValue;
  q?: string;
  page?: number;
  page_size?: number;
}

export interface EtfCoverage {
  code: string;
  name: string;
  fund_type: string | null;
  status: 'active' | 'delisted';
  last_seen_at: string | null;
  delisted_at: string | null;
  daily_first: string | null;
  daily_last: string | null;
  daily_rows: number;
  shares_last: string | null;
  shares_rows: number;
}

export interface EtfCoverageSummary {
  total: number;
  active: number;
  delisted: number;
  with_daily: number;
  with_shares: number;
  daily_rows: number;
  shares_rows: number;
}

export interface EtfCoveragePageResponse {
  rows: EtfCoverage[];
  total: number;
  page: number;
  page_size: number;
  summary: EtfCoverageSummary;
}

export interface EtfCoverageQuery {
  status?: 'all' | 'daily' | 'noDaily' | 'noShares' | 'delisted';
  q?: string;
  page?: number;
  page_size?: number;
  sort_by?: 'code' | 'daily_last' | 'daily_rows' | 'shares_rows';
  sort_order?: 'asc' | 'desc';
}

export interface DailyBar {
  date: string;
  open: number | null;
  close: number | null;
  high: number | null;
  low: number | null;
  volume: number | null;
  /** 未复权收盘；成交额/AUM 优先用它。 */
  raw_close?: number | null;
  /** 成交额（亿元），volume × 价格 × 100。 */
  amount_yi?: number | null;
  /** raw=未复权价；qfq_fallback=缺 raw 时用前复权价；mixed=周/月聚合内混合。 */
  amount_basis?: 'raw' | 'qfq_fallback' | 'mixed' | null;
  /** 当日发布份额（亿份，按发布日对齐；折算日会整倍跳变）。 */
  shares_yi?: number | null;
  /** 严格早于当日的最近一期份额（T-1 口径，策略 AUM 使用）。 */
  shares_t1_yi?: number | null;
  /** 份额跳变甄别结论：split=折算/合并（口径变化），flow=真实申赎。 */
  share_event?: 'split' | 'flow' | null;
  /** 折算倍率（仅 share_event=split）。 */
  share_ratio?: number | null;
  /** T-1 份额 × 当日价格（亿元），与策略口径一致。 */
  aum_yi?: number | null;
}

export interface SharesPoint {
  date: string;
  shares_yi: number;
  /** 该日份额跳变甄别结论；split 会在份额曲线打标。 */
  event?: 'split' | 'flow' | null;
  ratio?: number | null;
}

export interface SharesResponse {
  code: string;
  rows: SharesPoint[];
}

/** 腾讯实时行情: 二级市场现价, 不是 IOPV 参考净值。pct 为小数(0.0123 = +1.23%)。 */
export interface RealtimeQuote {
  name: string | null;
  price: number | null;
  prev_close: number | null;
  open: number | null;
  high: number | null;
  low: number | null;
  change: number | null;
  pct: number | null;
  volume: number | null;
  amount_wan: number | null;
  time: string | null;
}

export interface RealtimeQuotesResponse {
  as_of: string;
  is_trading: boolean;
  quotes: Record<string, RealtimeQuote>;
}

export type KlinePeriod = 'day' | 'week' | 'month';

export interface KlineBar extends DailyBar {
  dif: number | null;
  dea: number | null;
  hist: number | null;
}

export type MacdTrend = 'rising' | 'falling' | 'flat';
export type MacdFlip = 'golden' | 'dead';
export type MacdZone = 'above' | 'below' | 'zero';

export interface MacdState {
  period: KlinePeriod;
  date: string;
  dif: number;
  dea: number;
  hist: number;
  hist_prev: number;
  trend: MacdTrend;
  flip: MacdFlip | null;
  zone: MacdZone;
}

export interface KlineResponse {
  code: string;
  period: KlinePeriod;
  bars: KlineBar[];
  state: MacdState | null;
}

export interface MacdStatesResponse {
  code: string;
  states: Record<KlinePeriod, MacdState | null>;
}
