import type {
  AllWeatherDayDetail,
  AllWeatherDaysPayload,
  CalendarMeta,
  CalendarMonth,
  CalendarYear,
  EtfCategoriesQuery,
  EtfCategoriesResponse,
  EtfCategoryRule,
  EtfCategoryValue,
  EtfCoverage,
  EtfCoveragePageResponse,
  EtfCoverageQuery,
  KlinePeriod,
  KlineResponse,
  MacdStatesResponse,
  MacroDailyPage,
  MacroHistoryResponse,
  RankingFactors,
  RankingMeta,
  RankingPage,
  RankingRunPage,
  RankingStrategy,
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

export function getJson<T>(path: string, timeoutMs?: number): Promise<T> {
  return request<T>(path, undefined, timeoutMs);
}

/** Ops 手动触发：长任务提交后立即返回 task_id。 */
export function postJson<T>(path: string, body?: unknown, timeoutMs = HEAVY_TIMEOUT_MS): Promise<T> {
  return request<T>(
    path,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    },
    timeoutMs,
  );
}

export const fetchEtfs = () => getJson<EtfCoverage[]>('/api/etfs');

export const fetchEtfCoverage = (params: EtfCoverageQuery = {}) => {
  const search = new URLSearchParams();
  if (params.status && params.status !== 'all') search.set('status', params.status);
  if (params.q?.trim()) search.set('q', params.q.trim());
  if (params.page) search.set('page', String(params.page));
  if (params.page_size) search.set('page_size', String(params.page_size));
  if (params.sort_by) search.set('sort_by', params.sort_by);
  if (params.sort_order) search.set('sort_order', params.sort_order);
  const query = search.toString();
  return getJson<EtfCoveragePageResponse>(
    `/api/etfs/coverage${query ? `?${query}` : ''}`,
  );
};

export const fetchEtfCategories = (params: EtfCategoriesQuery = {}) => {
  const search = new URLSearchParams({
    state: params.state ?? 'all',
    page: String(params.page ?? 1),
    page_size: String(params.page_size ?? 50),
  });
  if (params.category) search.set('category', params.category);
  if (params.q) search.set('q', params.q);
  return getJson<EtfCategoriesResponse>(`/api/etfs/categories?${search.toString()}`);
};

export const saveEtfCategories = (
  items: Array<{ code: string; category: EtfCategoryValue; note?: string | null }>,
) => postJson<{ updated: number }>('/api/etfs/categories', { items });

export const saveEtfCategoryRule = (rule: Partial<EtfCategoryRule> & { pattern: string; category: EtfCategoryValue }) =>
  postJson<{ rule: EtfCategoryRule }>('/api/etfs/categories/rules', rule);

export const deleteEtfCategoryRule = (ruleId: number) =>
  postJson<{ deleted: number }>(`/api/etfs/categories/rules/${ruleId}/delete`);

export const fetchAllWeatherDays = (params: {
  page: number;
  pageSize: number;
  status?: string | null;
}) => {
  const search = new URLSearchParams({
    page: String(params.page),
    page_size: String(params.pageSize),
  });
  if (params.status) search.set('status', params.status);
  return getJson<AllWeatherDaysPayload>(`/api/allweather/days?${search.toString()}`);
};

export const fetchAllWeatherDay = (date: string) =>
  getJson<AllWeatherDayDetail>(`/api/allweather/days/${encodeURIComponent(date)}`);

export const fetchShares = (code: string, limit: number) =>
  getJson<SharesResponse>(`/api/etfs/${code}/shares?limit=${limit}`);

export const fetchKline = (code: string, period: KlinePeriod, limit: number, live = false, end?: string | null) =>
  getJson<KlineResponse>(
    `/api/etfs/${code}/kline?period=${period}&limit=${limit}${live ? '&live=1' : ''}${end ? `&end=${end}` : ''}`,
  );

export const fetchMacdStates = (code: string) =>
  getJson<MacdStatesResponse>(`/api/etfs/${code}/macd-states`);

export const fetchRankingMeta = (strategy: RankingStrategy) =>
  getJson<RankingMeta>(`/api/rankings/meta?strategy=${strategy}`);

export const fetchRankingFactors = (strategy: RankingStrategy, date: string) =>
  getJson<RankingFactors>(
    `/api/rankings/factors?strategy=${strategy}&date=${encodeURIComponent(date)}`,
    HEAVY_TIMEOUT_MS,
  );

export const fetchRankingRuns = (params: {
  strategy: RankingStrategy;
  page: number;
  pageSize: number;
  status?: string | null;
}) => {
  const search = new URLSearchParams({
    strategy: params.strategy,
    page: String(params.page),
    page_size: String(params.pageSize),
  });
  if (params.status) search.set('status', params.status);
  return getJson<RankingRunPage>(`/api/rankings/runs?${search.toString()}`);
};

export const fetchRankingPage = (params: {
  strategy: RankingStrategy;
  date?: string | null;
  page: number;
  pageSize: number;
  q?: string;
}) => {
  const search = new URLSearchParams({
    strategy: params.strategy,
    page: String(params.page),
    page_size: String(params.pageSize),
  });
  if (params.date) search.set('date', params.date);
  if (params.q?.trim()) search.set('q', params.q.trim());
  return getJson<RankingPage>(`/api/rankings?${search.toString()}`);
};

export const fetchMacroDaily = (params: {
  page: number;
  pageSize: number;
  start?: string | null;
  end?: string | null;
}) => {
  const search = new URLSearchParams({
    page: String(params.page),
    page_size: String(params.pageSize),
  });
  if (params.start) search.set('start', params.start);
  if (params.end) search.set('end', params.end);
  return getJson<MacroDailyPage>(`/api/macro/daily?${search.toString()}`);
};

export const fetchMacroHistory = (params: { start?: string | null; end?: string | null }) => {
  const search = new URLSearchParams();
  if (params.start) search.set('start', params.start);
  if (params.end) search.set('end', params.end);
  const suffix = search.toString();
  return getJson<MacroHistoryResponse>(`/api/macro/history${suffix ? `?${suffix}` : ''}`);
};

export const fetchCalendarMeta = () => getJson<CalendarMeta>('/api/calendar/meta');

export const fetchCalendarMonth = (month: string) =>
  getJson<CalendarMonth>(`/api/calendar/month?month=${encodeURIComponent(month)}`);

export const fetchCalendarYear = (year: string) =>
  getJson<CalendarYear>(`/api/calendar/year?year=${encodeURIComponent(year)}`);
