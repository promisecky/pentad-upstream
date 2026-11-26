import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  fetchDailyAttribution,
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
  fetchDailyNode,
  fetchDailyNodes,
  fetchDailyScreen,
  fetchDailyStatus,
  fetchDailyTimeline,
  fetchMacroIntraday,
  fetchMacroOverview,
  refreshDailyLive,
  startDailyCoreRebuild,
  startDailyRebuild,
} from '../api/client';
import { loadStrategyCompare } from '../lib/compareCache';

export function useMacroOverview() {
  return useQuery({
    queryKey: ['macro', 'overview'],
    queryFn: fetchMacroOverview,
    staleTime: 60000,
  });
}

export function useMacroIntraday() {
  return useQuery({
    queryKey: ['macro', 'intraday'],
    queryFn: fetchMacroIntraday,
    staleTime: 30000,
    refetchInterval: 60000,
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
    retry: 1,
  });
}

/** 全量实时排名(约 3MB): 交易时段 10 分钟一批(与服务端缓存对齐), 手动刷新后立即重取。 */
export function useDailyLiveRanking(enabled: boolean) {
  return useQuery({
    queryKey: ['daily', 'live-ranking'],
    queryFn: fetchDailyLiveRanking,
    enabled,
    refetchInterval: (query) => (query.state.data?.live ? 600000 : 60000),
    staleTime: 540000,
  });
}

/** 手动全量拉取: 服务端清缓存立即重建; 成功后让预演与排名两个查询失效重取。 */
export function useRefreshDailyLive() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: refreshDailyLive,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['daily', 'live'] });
      queryClient.invalidateQueries({ queryKey: ['daily', 'live-ranking'] });
      queryClient.invalidateQueries({ queryKey: ['daily', 'defense'] });
      queryClient.invalidateQueries({ queryKey: ['strategy', 'overview'] });
      queryClient.invalidateQueries({ queryKey: ['quotes'] });
    },
  });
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

/** 该日所属的 core8 换仓节点: 间隔期内返回上一节点, 不按当日排名重排。 */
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
    // 先查轻量 revision；命中 IndexedDB 时不会请求 compare 全量数据。
    queryFn: () => loadStrategyCompare(start, end),
    staleTime: 60000,
    refetchOnMount: 'always',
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
) {
  return useQuery({
    queryKey: ['strategy', 'ledger', 'summary', group, start ?? null, end ?? null],
    queryFn: () => fetchStrategyLedgerSummary(group, start, end),
    staleTime: 120000,
    refetchOnMount: 'always',
    enabled,
  });
}
