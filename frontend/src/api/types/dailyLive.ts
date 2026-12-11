import type { DailyPick, StrategyPlanItem } from './daily';
import type { DailyScreenRow } from './dailyScreen';

/** 当前持仓行: 来自上一换仓节点的持仓名单, 不含因子拆解(细节在底部全量表)。 */
export interface LiveHeldPick {
  code: string;
  name: string | null;
  core_rank: number;
  core_score: number;
  /** hold=节点继续持有 / buy=节点新买入(卖出名单在下一节点的 action=sell)。 */
  action: 'hold' | 'buy';
  /** 换仓节点日收盘价: 持仓期涨跌幅基准。 */
  node_close?: number | null;
  /** 今日实时排名; null=未进候选池(如规模/类型被筛掉), 等价于跌出缓冲带。 */
  today_rank?: number | null;
}

/** 今日实时 TOP N 行: 只用于对照卡片, 不含因子拆解(细节在底部全量表)。 */
export interface TodayTopPick {
  rank: number;
  code: string;
  name: string | null;
  score: number;
  /** 换仓节点日收盘价: 与持仓共用同一基准, 看本轮周期内 TOP 名的涨跌。 */
  node_close?: number | null;
  /** 前一交易日收盘排名；排名变化 = 昨日 → 今日。 */
  prev_rank?: number | null;
}

/** 盘中核心调仓预估：mode=rebalance 表示今天是节点，收盘后以正式节点为准。 */
export interface LiveCoreActions {
  mode: 'rebalance' | 'hold' | 'defense_trigger';
  note: string;
  /** 生成这份动作的预演日/快照时间；排名卡与操作卡必须引用同一份。 */
  signal_date?: string;
  last_node?: string | null;
  as_of?: string | null;
  hold: StrategyPlanItem[];
  sell: StrategyPlanItem[];
  buy: StrategyPlanItem[];
}

/** 今日盘中预选: 实时现价合成今日K线算出, 不落库; live=false 时只有原因。 */
export interface DailyLive {
  live: boolean;
  reason?: string;
  signal_date: string;
  rule_version?: string;
  generated_at?: string;
  codes_with_bar?: number;
  codes_with_enough_history?: number;
  scored?: number;
  min_aum_yi?: number;
  shares_available?: number;
  /** 行情时间戳(YYYY-MM-DD HH:MM:SS), 说明预选基于哪个时点的价格。 */
  as_of?: string | null;
  is_trading?: boolean;
  /** intraday=盘中预估；close=15:00 后本轮已锁定、待账本落库。 */
  phase?: 'intraday' | 'close';
  last_day?: string;
  /** 今日是否换仓; 非换仓日目标=沿用上一节点持仓(策略忠实语义, 不虚拟调仓)。 */
  rebalance?: boolean;
  next_rebalance?: string | null;
  last_node?: string | null;
  picks?: { core: DailyPick[]; baseline_codes: string[] };
  /** 今日实时排名前 N(默认 10): 左卡「今日 TOP」对照, 与节点持仓并排看。 */
  today_top?: TodayTopPick[];
  /** 买入区边界(前 N 名)与缓冲带边界(已持有排名 ≤ N 继续持有)。 */
  hold_top?: number;
  buffer_rank?: number;
  /** 盘中核心调仓预估：持有/卖出/买入。 */
  actions?: LiveCoreActions;
  /** 防御排名排除集；进攻排名列表据此隐藏。 */
  defense_excluded?: string[];
  /** 上一节点持仓(当前持仓卡的右卡数据源); 收盘后由正式节点快照补位。 */
  held?: LiveHeldPick[];
  /** 服务端响应时的 unix 秒, 前端与 as_of 一起算行情新鲜度。 */
  server_now?: number;
  server_now_ms?: number;
  computed_at_ms?: number;
  expires_at_ms?: number;
  ttl_sec?: number;
  /** 实测耗时(秒): 全量行情冷拉 + 评分重算, 「手动全量拉取」按钮的结果展示。 */
  timing?: { quotes_sec: number; scoring_sec: number };
}

/** 今日全量实时排名: 与收盘筛选同构(行形状同 DailyScreenRow), 交易时段 10 分钟一批。 */
export interface DailyLiveRanking {
  live: boolean;
  reason?: string;
  signal_date: string;
  as_of?: string | null;
  scored?: number;
  server_now?: number;
  server_now_ms?: number;
  computed_at_ms?: number;
  expires_at_ms?: number;
  ttl_sec?: number;
  /** 防御排名排除集；进攻排名列表据此隐藏。 */
  excluded?: string[];
  /** 与 rows 同一份 _compute 快照的持仓/目标/换仓预估，今日页两张卡共用。 */
  held?: LiveHeldPick[];
  target?: string[];
  actions?: LiveCoreActions;
  rebalance?: boolean;
  defense_trigger?: boolean;
  next_rebalance?: string | null;
  last_node?: string | null;
  hold_top?: number;
  buffer_rank?: number;
  /** 昨日排名快照是否可用；true 时 prev_rank 为空表示昨日未入池。 */
  prev_rank_available?: boolean;
  rows: DailyScreenRow[];
}

/** 手动全量拉取现在是后台任务；前端轮询这个状态。 */
export interface DailyLiveRefresh {
  state: 'idle' | 'running' | 'done' | 'failed';
  phase?: 'idle' | 'starting' | 'picks' | 'ranking' | 'done' | 'failed';
  phase_index?: number;
  phase_total?: number;
  started_at: string | null;
  started_at_ms?: number | null;
  finished_at: string | null;
  finished_at_ms?: number | null;
  elapsed_ms?: number | null;
  server_now_ms?: number;
  refreshed_at: string | null;
  ranking_rows: number;
  error: string | null;
}
