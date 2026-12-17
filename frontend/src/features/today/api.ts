import { getJson } from '@/api/client';
import type {
  TodayMacroSection,
  TodayOfficialSection,
  TodayRankingsSection,
  TodayRebalanceSection,
  TodaySegment,
  TodayStatus,
  TodayStrategySection,
} from '@/api/types/today';

/** 今日页按数据来源拆分的 section API；每个 section 自带来源与时间口径。 */
export const fetchTodayStatus = () => getJson<TodayStatus>('/api/today/status');

export const fetchTodayMacro = () => getJson<TodayMacroSection>('/api/today/macro');

export const fetchTodayStrategy = () => getJson<TodayStrategySection>('/api/today/strategy');

export const fetchTodayHoldings = () => getJson<TodayOfficialSection>('/api/today/holdings');

export const fetchTodayRebalance = () => getJson<TodayRebalanceSection>('/api/today/rebalance');

export const fetchTodayRankings = () => getJson<TodayRankingsSection>('/api/today/rankings');

export const fetchTodayOfficial = () => getJson<TodayOfficialSection>('/api/today/official');

export const fetchTodaySegment = () => getJson<TodaySegment>('/api/today/segment');
