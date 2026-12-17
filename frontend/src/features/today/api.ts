import { getJson } from '@/api/client';
import type { TodayContext, TodayOverview } from '@/api/types/today';

/** 今日页两个只读接口：15 秒实时总览 + 60 秒策略依据上下文。 */
export const fetchTodayOverview = () => getJson<TodayOverview>('/api/today');

export const fetchTodayContext = () => getJson<TodayContext>('/api/today/context');
