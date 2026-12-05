import type {
  ArchitecturePayload,
  BootstrapStatus,
  CalendarRefreshStatus,
  CalendarResponse,
  DailyAttribution,
  DefenseBasket,
  DefenseHistory,
  DailyCoreNode,
  DailyDetail,
  DailyHoldingSpell,
  DailyLive,
  DailyLiveRanking,
  DailyLiveRefresh,
  DailyNodeDetail,
  DailyNodeRow,
  DailyRow,
  DailyScreen,
  DatasetSummary,
  EtfCoverage,
  IndexCoverage,
  JobsResponse,
  KlinePeriod,
  MacroIntraday,
  MacroLiveSummary,
  MacroOverview,
  KlineResponse,
  MacdStatesResponse,
  RealtimeQuotesResponse,
  RebuildStatus,
  SchedulerStatus,
  SchedulesResponse,
  StrategyEntityNav,
  StrategyEntityNodes,
  StrategyEntityEvent,
  StrategyEntityToday,
  StrategyEntityTrade,
  StrategyCompare,
  StrategyLedger,
  StrategyLedgerSummary,
  StrategyOverview,
  SharesResponse,
} from './types';

const API_BASE = import.meta.env.BASE_URL.replace(/\/$/, '');
const TIMEOUT_MS = 20000;
/** 全市场筛选/评分首次计算约 10 秒, 与普通查询分档, 避免日期切换被误判为失败。 */
const HEAVY_TIMEOUT_MS = 60000;

function withBase(path: string): string {
  return path.startsWith('/api') ? `${API_BASE}${path}` : path;
}

async function request<T>(path: string, init?: RequestInit, timeoutMs = TIMEOUT_MS): Promise<T> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(withBase(path), { cache: 'no-store', ...init, signal: controller.signal });
    if (!res.ok) {
      const text = await res.text();
      throw new Error(`${res.status} ${text.slice(0, 200)}`);
    }
    return (await res.json()) as T;
  } finally {
    window.clearTimeout(timer);
  }
}

function getJson<T>(path: string, timeoutMs?: number): Promise<T> {
  return request<T>(path, undefined, timeoutMs);
}

export const fetchEtfs = () => getJson<EtfCoverage[]>('/api/etfs');

export const fetchShares = (code: string, limit: number) =>
  getJson<SharesResponse>(`/api/etfs/${code}/shares?limit=${limit}`);

export const fetchKline = (code: string, period: KlinePeriod, limit: number, live = false, end?: string | null) =>
  getJson<KlineResponse>(
    `/api/etfs/${code}/kline?period=${period}&limit=${limit}${live ? '&live=1' : ''}${end ? `&end=${end}` : ''}`,
  );

export const fetchMacdStates = (code: string) =>
  getJson<MacdStatesResponse>(`/api/etfs/${code}/macd-states`);

export const fetchQuotes = (codes: string[]) =>
  getJson<RealtimeQuotesResponse>(`/api/etfs/quotes?codes=${encodeURIComponent(codes.join(','))}`);

export const fetchJobs = () => getJson<JobsResponse>('/api/data/jobs');

export const fetchScheduler = () => getJson<SchedulerStatus>('/api/data/scheduler');

export const fetchSchedules = () => getJson<SchedulesResponse>('/api/data/schedules');

export const fetchCalendar = (start: string, end: string, region = 'CN') =>
  getJson<CalendarResponse>(`/api/calendar?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}&region=${encodeURIComponent(region)}`);

export const startCalendarRefresh = () => request<{ state: string }>('/api/calendar/refresh', { method: 'POST' });

export const fetchCalendarRefresh = () => getJson<CalendarRefreshStatus>('/api/calendar/refresh/status');

export const fetchMacroOverview = () => getJson<MacroOverview>("/api/macro/overview", HEAVY_TIMEOUT_MS);
export const fetchMacroIntraday = () => getJson<MacroIntraday>("/api/macro/live", 20000);
export const fetchMacroLiveSummary = () => getJson<MacroLiveSummary>("/api/macro/live/summary", 10000);

export const fetchArchitecture = () => getJson<ArchitecturePayload>('/api/architecture', HEAVY_TIMEOUT_MS);

export const clearReadModel = (prefix?: string) =>
  request<{ ok: boolean; prefix: string | null }>(
    `/api/architecture/read-model/clear${prefix ? `?prefix=${encodeURIComponent(prefix)}` : ''}`,
    { method: 'POST' },
  );

export const fetchDatasetSummary = () => getJson<DatasetSummary>('/api/dataset/summary', HEAVY_TIMEOUT_MS);

export const fetchIndices = () => getJson<IndexCoverage[]>('/api/dataset/indices', HEAVY_TIMEOUT_MS);

export const startJob = (job: string) =>
  request<{ job: string; state: string }>('/api/data/jobs', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ job }),
  });

/** 一键准备: 空库按依赖顺序拉齐日度复盘所需的全部数据, 幂等可重跑。 */
export const startBootstrap = () =>
  request<BootstrapStatus>('/api/data/bootstrap', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: '{}',
  });

export const fetchBootstrap = () => getJson<BootstrapStatus>('/api/data/bootstrap');

function rangeQuery(start?: string, end?: string): string {
  const params = new URLSearchParams();
  if (start) params.set('start', start);
  if (end) params.set('end', end);
  const query = params.toString();
  return query ? `?${query}` : '';
}

export const fetchDailyDays = (start?: string, end?: string) =>
  getJson<DailyRow[]>(`/api/dailypick/days${rangeQuery(start, end)}`);

export const fetchDailyDay = (signalDate: string) => getJson<DailyDetail>(`/api/dailypick/days/${signalDate}`);

export const fetchDailyLive = () => getJson<DailyLive>('/api/dailypick/live');

/** 全量实时排名(约 3MB): 10 分钟一批, 前端配大超时。 */
export const fetchDailyLiveRanking = () => getJson<DailyLiveRanking>('/api/dailypick/live/ranking', HEAVY_TIMEOUT_MS);

/** 手动全量拉取: 服务端清缓存立即重建, 返回实测耗时。 */
export const refreshDailyLive = () =>
  request<DailyLiveRefresh>('/api/dailypick/live/refresh', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: '{}',
  });

export const fetchLiveRefreshStatus = () =>
  getJson<DailyLiveRefresh>('/api/dailypick/live/refresh/status');

export const fetchDailyScreen = (signalDate: string) =>
  getJson<DailyScreen>(`/api/dailypick/days/${signalDate}/screen`, HEAVY_TIMEOUT_MS);

export const fetchDailyNodes = (start?: string, end?: string) =>
  getJson<DailyNodeRow[]>(`/api/dailypick/nodes${rangeQuery(start, end)}`);

export const fetchDailyNode = (signalDate: string) =>
  getJson<DailyNodeDetail>(`/api/dailypick/nodes/${signalDate}`, HEAVY_TIMEOUT_MS);

export const fetchDailyTimeline = (start?: string, end?: string) =>
  getJson<DailyHoldingSpell[]>(`/api/dailypick/timeline${rangeQuery(start, end)}`);

export const fetchDefenseBasket = (date?: string) =>
  getJson<DefenseBasket>(`/api/dailypick/defense${date ? `?date=${encodeURIComponent(date)}` : ''}`);

export const fetchDefenseHistory = () => getJson<DefenseHistory>('/api/dailypick/defense/history', HEAVY_TIMEOUT_MS);

export const fetchStrategyNodes = (strategy: string, start?: string, end?: string) =>
  getJson<StrategyEntityNodes>(`/api/strategies/${strategy}/nodes${rangeQuery(start, end)}`);

export const fetchStrategyTrades = (strategy: string, start?: string, end?: string) =>
  getJson<{ strategy_id: string; trades: StrategyEntityTrade[] }>(`/api/strategies/${strategy}/trades${rangeQuery(start, end)}`);

export const fetchStrategyToday = (strategy: string) =>
  getJson<StrategyEntityToday>(`/api/strategies/${strategy}/today`);

export const fetchStrategyOverview = () => getJson<StrategyOverview>('/api/strategies/overview', HEAVY_TIMEOUT_MS);

export const fetchStrategyCompare = (start?: string, end?: string) =>
  getJson<StrategyCompare>(`/api/strategies/compare${rangeQuery(start, end)}`, HEAVY_TIMEOUT_MS);

export const fetchStrategyEvents = (strategy: string, start?: string, end?: string) =>
  getJson<{ strategy_id: string; events: StrategyEntityEvent[] }>(`/api/strategies/${strategy}/events${rangeQuery(start, end)}`);

export const fetchStrategyNav = (strategy: string, start?: string, end?: string) =>
  getJson<StrategyEntityNav>(`/api/strategies/${strategy}/nav${rangeQuery(start, end)}`);

export const fetchStrategyLedger = (strategy: string, start?: string, end?: string) =>
  getJson<StrategyLedger>(`/api/strategies/${strategy}/ledger${rangeQuery(start, end)}`);

export const fetchStrategyLedgerSummary = (
  group: 'week' | 'month',
  start?: string,
  end?: string,
  page?: number,
  pageSize?: number,
) => {
  const params = new URLSearchParams({ group });
  if (start) params.set('start', start);
  if (end) params.set('end', end);
  if (page) params.set('page', String(page));
  if (pageSize) params.set('page_size', String(pageSize));
  return getJson<StrategyLedgerSummary>(`/api/strategies/ledger?${params.toString()}`);
};

export const fetchDailyAttribution = (start?: string, end?: string) =>
  getJson<DailyAttribution>(`/api/dailypick/attribution${rangeQuery(start, end)}`);

export const fetchDailyStatus = () => getJson<RebuildStatus>('/api/dailypick/status');

export const startDailyRebuild = (startDate?: string, endDate?: string) =>
  request<{ state: string }>('/api/dailypick/rebuild', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ start_date: startDate, end_date: endDate }),
  });

export const fetchDailyCore = (date?: string) =>
  getJson<DailyCoreNode>(`/api/dailypick/core${date ? `?date=${encodeURIComponent(date)}` : ''}`);

export const fetchDailyCoreStatus = () => getJson<RebuildStatus>('/api/dailypick/core/status');

export const startDailyCoreRebuild = (startDate?: string, endDate?: string) =>
  request<{ state: string }>('/api/dailypick/core/rebuild', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ start_date: startDate, end_date: endDate }),
  });
