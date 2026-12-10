import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef } from 'react';
import {
  fetchDailyAttribution,
  fetchStrategyCompare,
  fetchStrategyNav,
  fetchStrategyNodes,
  fetchStrategyToday,
  fetchStrategyOverview,
  fetchStrategyEvents,
  fetchStrategyLedger,
  fetchStrategyLedgerSummary,
  fetchStrategyTrades,
  fetchDefenseBasket,
  fetchDefenseHistory,
  fetchDailyCore,
  fetchDailyCoreStatus,
  fetchDailyDay,
  fetchDailyDays,
  fetchDailyLive,
  fetchDailyLiveRanking,
  fetchLiveRefreshStatus,
  fetchDailyNode,
  fetchDailyNodes,
  fetchDailyScreen,
  fetchDailyStatus,
  fetchDailyTimeline,
  fetchMacroIntraday,
  fetchMacroLiveSummary,
  fetchMacroOverview,
  refreshDailyLive,
  startDailyCoreRebuild,
  startDailyRebuild,
} from '../api/client';

export function useMacroOverview() {
  return useQuery({
    queryKey: ['macro', 'overview'],
    queryFn: fetchMacroOverview,
    staleTime: 60000,
  });
}

export function useMacroIntraday(options: { adaptive?: boolean; refetchInterval?: number } = {}) {
  const { adaptive = false, refetchInterval = 60000 } = options;
  return useQuery({
    queryKey: ['macro', 'intraday'],
    queryFn: fetchMacroIntraday,
    staleTime: 10000,
    refetchInterval: adaptive
      ? (query) => {
          const data = query.state.data;
          if (data?.sampling_active) return 15000;
          if (data?.is_trading_day && data?.next_sample_at_ms != null) return 60000;
          return 300000;
        }
      : refetchInterval,
    retry: false, // 轮询接口失败交给下一轮, 避免上游抖动时叠加重试
  });
}

/** 今日页市场温度的轻量源：只拉当前汇总，不含今日 points。 */
export function useMacroLiveSummary(refetchInterval = 15000, enabled = true) {
  return useQuery({
    queryKey: ['macro', 'live-summary'],
    queryFn: fetchMacroLiveSummary,
    staleTime: 10000,
    refetchInterval,
    retry: false,
    enabled,
  });
}

export function useDailyDays() {
  return useQuery({ queryKey: ['daily', 'days'], queryFn: () => fetchDailyDays() });
}

export function useDailyDay(signalDate: string | undefined) {
  return useQuery({
    queryKey: ['daily', 'day', signalDate],
    queryFn: () => fetchDailyDay(signalDate as string),
    enabled: Boolean(signalDate),
  });
}

/** 筛选漏斗 + 全量排名: 首次计算约数秒(后端 120 秒缓存), 同一信号日切回不再重算。 */
export function useDailyScreen(signalDate: string | undefined) {
  return useQuery({
    queryKey: ['daily', 'screen', signalDate],
    queryFn: () => fetchDailyScreen(signalDate as string),
    enabled: Boolean(signalDate),
    staleTime: 120000,
  });
}

/** 今日盘中预选(轻量): 交易时段每分钟一次(与服务端缓存对齐), 现价列由行情接口 15 秒轮询。 */
export function useDailyLive() {
  return useQuery({
    queryKey: ['daily', 'live'],
    queryFn: fetchDailyLive,
    refetchInterval: (query) => (query.state.data?.is_trading ? 60000 : 300000),
    retry: false,
  });
}

/** 全量实时排名(约 3MB): 交易时段 10 分钟一批(与服务端缓存对齐), 手动刷新后立即重取。 */
export function useDailyLiveRanking(enabled: boolean) {
  return useQuery({
    queryKey: ['daily', 'live-ranking'],
    queryFn: fetchDailyLiveRanking,
    enabled,
    refetchInterval: (query) => {
      const data = query.state.data;
      if (!data?.live) return 60000;
      if (data.expires_at_ms == null || data.server_now_ms == null) return 600000;
      return Math.min(600000, Math.max(15000, data.expires_at_ms - data.server_now_ms));
    },
    retry: false, // 轮询接口失败交给下一轮, 避免上游抖动时叠加重试
    staleTime: 540000,
  });
}

/** 手动全量拉取: 服务端后台重建，立即返回；完成后由 status 轮询触发失效重取。 */
export function useRefreshDailyLive() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: refreshDailyLive,
    onSuccess: (data) => {
      queryClient.setQueryData(['daily', 'live-refresh-status'], data);
    },
  });
}

/** 后台刷新状态轮询：running 时 1.5 秒一次；done 后一次性失效实时查询。 */
export function useLiveRefreshStatus(enabled = true) {
  const queryClient = useQueryClient();
  const lastDone = useRef<string | null>(null);
  const query = useQuery({
    queryKey: ['daily', 'live-refresh-status'],
    queryFn: fetchLiveRefreshStatus,
    enabled,
    staleTime: 0,
    refetchInterval: (q) => (q.state.data?.state === 'running' ? 1500 : false),
  });
  useEffect(() => {
    const data = query.data;
    if (!data || data.state !== 'done' || !data.refreshed_at) return;
    if (lastDone.current === data.refreshed_at) return;
    lastDone.current = data.refreshed_at;
    for (const key of [
      ['daily', 'live'],
      ['daily', 'live-ranking'],
      ['daily', 'defense'],
      ['strategy', 'overview'],
      ['quotes'],
      ['macro', 'intraday'],
    ]) {
      queryClient.invalidateQueries({ queryKey: key });
    }
  }, [query.data, queryClient]);
  return query;
}

/** 防御篮子：今日页需要盘中更新时传 refetchInterval=60000；其他页面默认 5 分钟。 */
export function useDefenseBasket(refetchInterval?: number) {
  return useQuery({
    queryKey: ['daily', 'defense'],
    queryFn: () => fetchDefenseBasket(),
    staleTime: refetchInterval ?? 300000,
    refetchInterval,
  });
}

/** 历史防御节点：按节点日重建当时的候选/入选状态，用于解释“为什么这样筛”。 */
export function useDefenseBasketAt(date: string, enabled = true) {
  return useQuery({
    queryKey: ['daily', 'defense', date],
    queryFn: () => fetchDefenseBasket(date),
    staleTime: 300000,
    enabled,
  });
}

export function useDefenseHistory() {
  return useQuery({ queryKey: ['daily', 'defense-history'], queryFn: fetchDefenseHistory, staleTime: 300000 });
}

export function useDailyAttribution() {
  return useQuery({ queryKey: ['daily', 'attribution'], queryFn: () => fetchDailyAttribution() });
}

export function useDailyStatus() {
  return useQuery({
    queryKey: ['daily', 'status'],
    queryFn: fetchDailyStatus,
    refetchInterval: (query) => (query.state.data?.state === 'running' ? 1500 : false),
  });
}

export function useRebuildDaily() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => startDailyRebuild(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['daily', 'status'] }),
  });
}

/** 该日所属的 进攻策略换仓节点: 间隔期内返回上一节点, 不按当日排名重排。 */
export function useDailyCore(date: string | undefined) {
  return useQuery({
    queryKey: ['daily', 'core', date],
    queryFn: () => fetchDailyCore(date),
    enabled: Boolean(date),
    retry: false,
  });
}

export function useDailyCoreStatus() {
  return useQuery({
    queryKey: ['daily', 'core', 'status'],
    queryFn: fetchDailyCoreStatus,
    refetchInterval: (query) => (query.state.data?.state === 'running' ? 1500 : false),
  });
}

export function useRebuildDailyCore() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => startDailyCoreRebuild(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['daily', 'core', 'status'] }),
  });
}

/** 换仓节点列表: 节点的持仓/买卖计数在回填完成后才变, 沿用节点重算的失效范围。 */
export function useDailyNodes() {
  return useQuery({ queryKey: ['daily', 'nodes'], queryFn: () => fetchDailyNodes() });
}

/** 节点明细: 持仓/卖出/评分前 20 的价格与区间收益, 纯读节点表与日K。 */
export function useDailyNode(signalDate: string | undefined) {
  return useQuery({
    queryKey: ['daily', 'node', signalDate],
    queryFn: () => fetchDailyNode(signalDate as string),
    enabled: Boolean(signalDate),
    retry: false,
  });
}

export function useDailyTimeline() {
  return useQuery({ queryKey: ['daily', 'timeline'], queryFn: () => fetchDailyTimeline() });
}


export function useStrategyNodes(strategy: string) {
  return useQuery({
    queryKey: ['strategy', 'nodes', strategy],
    queryFn: () => fetchStrategyNodes(strategy),
    staleTime: 300000,
  });
}

export function useStrategyNav(strategy: string) {
  return useQuery({
    queryKey: ['strategy', 'nav', strategy],
    queryFn: () => fetchStrategyNav(strategy),
    staleTime: 300000,
  });
}


export function useStrategyToday(strategy: string) {
  return useQuery({
    queryKey: ['strategy', 'today', strategy],
    queryFn: () => fetchStrategyToday(strategy),
    staleTime: 60000,
  });
}

/** 三策略今日同屏总览: 一次请求同时拿到宏观、三套持仓/收益、下一节点。 */
export function useStrategyOverview() {
  return useQuery({
    queryKey: ['strategy', 'overview'],
    queryFn: fetchStrategyOverview,
    staleTime: 60000,
    refetchInterval: (query) => (query.state.data?.live ? 60000 : false),
  });
}

/** 三策略 + 沪深300 同轴对比; start/end 变化时后端按区间重新归零。 */
export function useStrategyCompare(start?: string, end?: string) {
  return useQuery({
    queryKey: ['strategy', 'compare', start ?? null, end ?? null],
    queryFn: () => fetchStrategyCompare(start, end),
    staleTime: 300000,
  });
}

export function useStrategyEvents(strategy: string) {
  return useQuery({
    queryKey: ['strategy', 'events', strategy],
    queryFn: () => fetchStrategyEvents(strategy),
    staleTime: 300000,
  });
}


export function useStrategyTrades(strategy: string, start?: string, end?: string) {
  return useQuery({
    queryKey: ['strategy', 'trades', strategy, start, end],
    queryFn: () => fetchStrategyTrades(strategy, start, end),
    staleTime: 300000,
  });
}

/** 单策略日度账本：每日持仓 + 原子成交 + 决策段。 */
export function useStrategyLedger(strategy: string, start?: string, end?: string, enabled = true) {
  return useQuery({
    queryKey: ['strategy', 'ledger', strategy, start ?? null, end ?? null],
    queryFn: () => fetchStrategyLedger(strategy, start, end),
    staleTime: 120000,
    enabled,
  });
}

/** 周/月汇总：从三策略日度账本按同一周期键聚合。 */
export function useStrategyLedgerSummary(
  group: 'week' | 'month',
  start?: string,
  end?: string,
  enabled = true,
  page?: number,
  pageSize?: number,
) {
  return useQuery({
    queryKey: ['strategy', 'ledger', 'summary', group, start ?? null, end ?? null, page ?? null, pageSize ?? null],
    queryFn: () => fetchStrategyLedgerSummary(group, start, end, page, pageSize),
    staleTime: 120000,
    refetchOnMount: 'always',
    enabled,
  });
}
