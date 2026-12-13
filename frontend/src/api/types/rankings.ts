/** 运维 · 每日排名（L4 事实 ranking_daily）的分页查询与覆盖观测。 */

export type RankingStrategy = 'attack' | 'defense';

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
  status_kind?: 'selected' | 'ma60_below' | 'top3_full' | 'corr' | 'candidate' | string;
  ma60_ok?: boolean;
}

export interface RankingRow {
  rank: number;
  code: string;
  name: string | null;
  score: number | null;
  status: string | null;
  in_pool: number;
  shares_through: string | null;
  qfq_revision: string | null;
  rule_version: string;
  generated_at: string | null;
}

export interface RankingCoverage {
  /** ok=有排名；empty=已计算但候选为空；failed=计算失败；null=旧库无运行槽位。 */
  status?: 'ok' | 'empty' | 'failed' | null;
  generated_at: string | null;
  qfq_revision: string | null;
  shares_through: string | null;
  rule_versions: string[];
  /** 当日候选池规模（rank 非空）。 */
  pool_size?: number | null;
  /** 计算当日有 K 线的标的总数。 */
  universe?: number | null;
  duration_ms?: number | null;
  error?: string | null;
  /** attack 截面秩最低样本；不足时所有因子中性 0。 */
  min_sample?: number | null;
  /** rank=正常截面分；neutral=样本不足，策略分全部为 0。 */
  score_basis?: 'rank' | 'neutral' | null;
}

export interface RankingPage {
  strategy: RankingStrategy;
  date: string | null;
  page: number;
  page_size: number;
  total: number;
  rows: RankingRow[];
  latest_date: string | null;
  coverage?: RankingCoverage;
}

export interface RankingDay {
  signal_date: string;
  rows: number;
  best: number | null;
  worst: number | null;
  generated_at: string | null;
}

export interface RankingDays {
  strategy: RankingStrategy;
  total: number;
  limit: number;
  offset: number;
  days: RankingDay[];
}

export interface RankingLatestDay {
  signal_date: string;
  rows: number;
  status?: 'ok' | 'empty' | 'failed' | null;
  universe?: number | null;
  duration_ms?: number | null;
  error?: string | null;
  generated_at: string | null;
  qfq_revision: string | null;
  shares_through: string | null;
  rule_versions: string[];
}

export interface RankingMeta {
  strategy: RankingStrategy;
  rows: number;
  days: number;
  first_date: string | null;
  last_date: string | null;
  expected_days: number;
  /** 完全没有运行记录的交易日（未计算）。 */
  missing_days: number;
  /** 已计算但候选为空的交易日（有效结果）。 */
  empty_days: number;
  /** 计算失败的交易日（有运行记录但不可用）。 */
  failed_days: number;
  latest_daily_date: string | null;
  stale: boolean;
  latest_day: RankingLatestDay | null;
}


/** 每个交易日、每种策略一行的运行槽位（含空候选/失败）。 */
export interface RankingRunRow {
  signal_date: string;
  status: 'ok' | 'empty' | 'failed';
  rows_total: number;
  universe: number | null;
  shares_through: string | null;
  qfq_revision: string | null;
  rule_version: string;
  data_through: string | null;
  duration_ms: number | null;
  error: string | null;
  generated_at: string | null;
}

export interface RankingRunPage {
  strategy: RankingStrategy;
  page: number;
  page_size: number;
  total: number;
  rows: RankingRunRow[];
}


export interface RankingFactorDetail {
  stage_text?: string | null;
  core_factors?: CoreFactor[] | null;
}

/** 某日展开行所需的紧凑因子明细；defense 的 detail 是候选指标对象。 */
export interface RankingFactors {
  strategy: RankingStrategy;
  date: string;
  scored?: number | null;
  details: Record<string, RankingFactorDetail | DefenseCandidate>;
}
