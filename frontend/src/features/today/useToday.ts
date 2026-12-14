import { useQuery } from '@tanstack/react-query';
import {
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

/** 排名快照每 60 秒生成一次；折叠区展开后才请求。 */
export function useTodayRankings(enabled = true) {
  return useQuery({
    queryKey: ['today', 'rankings'],
    queryFn: fetchTodayRankings,
    enabled,
    refetchInterval: enabled ? 60_000 : false,
    staleTime: 30_000,
  });
}

/** 最近正式记录：只在主卡是盘中预估时作为「策略输入」读取。 */
export function useTodayOfficial(enabled = true) {
  return useQuery({
    queryKey: ['today', 'official'],
    queryFn: fetchTodayOfficial,
    enabled,
    refetchInterval: enabled ? 60_000 : false,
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
