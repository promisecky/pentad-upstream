import { useQuery } from '@tanstack/react-query';
import {
  fetchTodayHoldings,
  fetchTodayMacro,
  fetchTodayOfficial,
  fetchTodayRankings,
  fetchTodaySegment,
  fetchTodayStatus,
  fetchTodayStrategy,
} from './api';

/** 盘中状态 15 秒刷新；收盘后仍按同口径读取。 */
export function useTodayStatus() {
  return useQuery({
    queryKey: ['today', 'status'],
    queryFn: fetchTodayStatus,
    refetchInterval: 15_000,
    staleTime: 10_000,
  });
}

/** 宏观快照每 15 秒采样一次。 */
export function useTodayMacro() {
  return useQuery({
    queryKey: ['today', 'macro'],
    queryFn: fetchTodayMacro,
    refetchInterval: 15_000,
    staleTime: 10_000,
  });
}

/** 策略预估依赖宏观与排名；与宏观同频刷新。 */
export function useTodayStrategy() {
  return useQuery({
    queryKey: ['today', 'strategy'],
    queryFn: fetchTodayStrategy,
    refetchInterval: 15_000,
    staleTime: 10_000,
  });
}

/** 排名快照每 60 秒生成一次。 */
export function useTodayRankings() {
  return useQuery({
    queryKey: ['today', 'rankings'],
    queryFn: fetchTodayRankings,
    refetchInterval: 60_000,
    staleTime: 30_000,
  });
}

/** 持仓来自最近一次正式记录，盘中不变，低频刷新即可。 */
export function useTodayHoldings() {
  return useQuery({
    queryKey: ['today', 'holdings'],
    queryFn: fetchTodayHoldings,
    refetchInterval: 60_000,
    staleTime: 30_000,
  });
}

/** 最近正式记录明细，低频刷新。 */
export function useTodayOfficial() {
  return useQuery({
    queryKey: ['today', 'official'],
    queryFn: fetchTodayOfficial,
    refetchInterval: 60_000,
    staleTime: 30_000,
  });
}

/** 最近调仓日 → 最近交易日的区间统计；只在正式数据变化时变化。 */
export function useTodaySegment() {
  return useQuery({
    queryKey: ['today', 'segment'],
    queryFn: fetchTodaySegment,
    refetchInterval: 60_000,
    staleTime: 30_000,
  });
}
