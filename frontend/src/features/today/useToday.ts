import { useQuery } from '@tanstack/react-query';
import { fetchTodayContext, fetchTodayOverview } from './api';

/** 今日实时总览：盘中状态、宏观、策略、正式记录与换仓情况，15 秒刷新。 */
export function useTodayOverview() {
  return useQuery({
    queryKey: ['today', 'overview'],
    queryFn: fetchTodayOverview,
    refetchInterval: 15_000,
    staleTime: 10_000,
  });
}

/** 策略依据上下文：排名快照 60 秒生成，区间统计随正式数据更新，60 秒刷新。 */
export function useTodayContext() {
  return useQuery({
    queryKey: ['today', 'context'],
    queryFn: fetchTodayContext,
    refetchInterval: 60_000,
    staleTime: 30_000,
  });
}
