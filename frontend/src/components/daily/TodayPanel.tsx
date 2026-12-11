import { Alert, Card, Col, Row, Space } from 'antd';
import { useEffect, useMemo } from 'react';
import type { CoreFactor, DailyRow, RealtimeQuote } from '../../api/types';
import {
  useDailyCore,
  useDailyDays,
  useDailyLive,
  useDailyLiveRanking,
  useDailyScreen,
  useLiveRefreshStatus,
  useDefenseBasket,
  useRefreshDailyLive,
  useStrategyOverview,
} from '../../hooks/useDailyPick';
import { useQuotes } from '../../hooks/useQuotes';
import { todayStr } from '../common/format';
import CoreRankingCard, { type CoreHeldRank, type CoreRankRow } from './CoreRankingCard';
import DefenseRankingCard from './DefenseRankingCard';
import TodayDashboard from './TodayDashboard';
import TodayHoldingsCard from './TodayHoldingsCard';
import TodayOperationsCard from './TodayOperationsCard';
import TodayRankingProgress from './TodayRankingProgress';
import type { RankingPreview } from './StrategyRankingCard';

interface HeldRef {
  name: string | null;
  coreRank: number | null;
  action: string;
  nodeClose: number | null;
  todayRank: number | null;
}

interface CoreBase {
  rank: number;
  code: string;
  name: string | null;
  score: number | null;
  nodeClose: number | null;
  prevRank: number | null;
  lastClose: number | null;
  lastPct: number | null;
  theme: string | null;
  stage: string | null;
  reasonText: string | null;
  factors: CoreFactor[] | null;
}

/**
 * 今日实时看板：时钟/交易状态 + 宏观 + 进攻/防御两套策略 + 市场温度 + 进攻/防御排名 + 持仓对照 + K 线。
 * 盘中读实时排名，非盘中/非交易日读最近收盘快照，排名始终可见。
 */
export default function TodayPanel() {
  const today = todayStr();
  const overview = useStrategyOverview();
  const live = useDailyLive();
  const liveOn = Boolean(live.data?.live);
  const days = useDailyDays();
  const latestClose = useMemo(
    () => [...(days.data ?? [])].reverse().find((row) => (row.scored ?? 0) > 0 && row.signal_date <= today),
    [days.data, today],
  );
  const latestSettled = useMemo<DailyRow | undefined>(
    () => [...(days.data ?? [])].reverse().find((row) => row.universe_mean != null || row.core_mean != null),
    [days.data],
  );
  const closeDate = latestClose?.signal_date;
  const screen = useDailyScreen(liveOn ? undefined : closeDate);
  const liveRanking = useDailyLiveRanking(liveOn);
  const coreNode = useDailyCore(liveOn ? undefined : closeDate);
  const defense = useDefenseBasket(liveOn ? 60_000 : undefined);
  const refresh = useRefreshDailyLive();
  const refreshStatus = useLiveRefreshStatus();
  const refreshing = refresh.isPending || refreshStatus.data?.state === 'running';


  const coreBase = useMemo<CoreBase[]>(() => {
    const liveRows = liveRanking.data?.rows ?? [];
    if (liveOn && liveRows.length > 0) {
      return liveRows
        .filter((row) => row.attack_rank != null)
        .map((row) => ({
          rank: row.attack_rank as number,
          code: row.code,
          name: row.name,
          score: row.attack_score,
          nodeClose: row.node_close ?? null,
          prevRank: row.prev_rank ?? null,
          lastClose: row.last_close ?? row.quote?.price ?? null,
          lastPct: row.quote?.pct ?? row.last_pct ?? null,
          theme: row.theme,
          stage: row.stage_text,
          reasonText: row.reason_text,
          factors: row.core_factors,
        }))
        .sort((a, b) => a.rank - b.rank);
    }
    if (liveOn) {
      // 全量排名未返回/失败时，先用轻量 live 的 today_top 兜底，排名不能整块消失。
      return (live.data?.today_top ?? [])
        .map((row) => ({
          rank: row.rank,
          code: row.code,
          name: row.name,
          score: row.score,
          nodeClose: row.node_close ?? null,
          prevRank: row.prev_rank ?? null,
          lastClose: null,
          lastPct: null,
          theme: null,
          stage: null,
          reasonText: null,
          factors: null,
        }))
        .sort((a, b) => a.rank - b.rank);
    }
    return (screen.data?.rows ?? [])
      .filter((row) => row.attack_rank != null)
      .map((row) => ({
        rank: row.attack_rank as number,
        code: row.code,
        name: row.name,
        score: row.attack_score,
        nodeClose: row.node_close ?? null,
        prevRank: row.prev_rank ?? null,
        lastClose: row.last_close ?? null,
        lastPct: row.last_pct ?? null,
        theme: row.theme,
        stage: row.stage_text,
        reasonText: row.reason_text,
        factors: row.core_factors,
      }))
      .sort((a, b) => a.rank - b.rank);
  }, [liveOn, liveRanking.data, live.data, screen.data]);

  const heldMap = useMemo(() => {
    const map = new Map<string, HeldRef>();
    if (liveOn) {
      // 优先用全量排名响应的持仓: 它和 rows/下一节点预览来自同一份 _compute 快照，
      // 避免 60 秒轻量预演与 10 分钟排名各用一套持仓/目标。
      for (const holding of liveRanking.data?.held ?? live.data?.held ?? []) {
        map.set(holding.code, {
          name: holding.name ?? null,
          coreRank: holding.core_rank,
          action: holding.action,
          nodeClose: holding.node_close ?? null,
          todayRank: holding.today_rank ?? null,
        });
      }
    } else {
      // 收盘模式以日度账本的当前持仓为准；节点目标在「今日操作」里单独展示。
      for (const holding of overview.data?.strategies.core.holdings ?? []) {
        map.set(holding.code, {
          name: holding.name ?? null,
          coreRank: holding.node_rank ?? null,
          action: holding.action ?? 'hold',
          nodeClose: null,
          todayRank: null,
        });
      }
    }
    return map;
  }, [liveOn, liveRanking.data, live.data, overview.data]);

  const targetSet = useMemo(() => {
    if (liveOn) {
      const target = liveRanking.data?.target;
      if (target) return new Set(target);
      return new Set((live.data?.picks?.core ?? []).map((pick) => pick.code));
    }
    return new Set((coreNode.data?.holdings ?? []).map((holding) => holding.code));
  }, [liveOn, liveRanking.data, live.data, coreNode.data]);

  const defenseRows = useMemo(() => defense.data?.ranking ?? [], [defense.data]);

  const quoteCodes = useMemo(() => {
    const codes = new Set<string>();
    for (const row of coreBase.slice(0, 40)) codes.add(row.code);
    for (const code of heldMap.keys()) codes.add(code);
    for (const row of defenseRows.slice(0, 40)) codes.add(row.code);
    for (const holding of overview.data?.strategies.core.holdings ?? []) codes.add(holding.code);
    for (const holding of overview.data?.strategies.defense.holdings ?? []) codes.add(holding.code);
    return Array.from(codes);
  }, [coreBase, heldMap, defenseRows, overview.data]);
  const quotes = useQuotes(quoteCodes, quoteCodes.length > 0);
  // 全量实时排名行内嵌全市场行情：防御表排在前 40 之外的行也能拿到今日涨跌，
  // 否则会退回数据日 last_pct，被误读成「今日涨跌」。useQuotes 覆盖的行更新更频繁，优先覆盖。
  const defenseQuotes = useMemo<Record<string, { pct: number | null }>>(() => {
    const merged: Record<string, { pct: number | null }> = {};
    for (const row of liveRanking.data?.rows ?? []) {
      if (row.quote) merged[row.code] = row.quote;
    }
    return Object.assign(merged, quotes.data?.quotes ?? {});
  }, [liveRanking.data, quotes.data]);
  const quotesTrading = quotes.data?.is_trading;
  const liveTrading = live.data?.is_trading;
  const liveRefetch = live.refetch;

  // 开盘后行情接口先发现 is_trading；主动触发一次 live 查询，避免等到 5 分钟轮询才切到盘中。
  useEffect(() => {
    if (quotesTrading && !liveTrading) {
      void liveRefetch();
    }
  }, [quotesTrading, liveTrading, liveRefetch]);

  const coreRows = useMemo<CoreRankRow[]>(
    () =>
      coreBase.map((row) => {
        const held = heldMap.get(row.code);
        const quote = quotes.data?.quotes[row.code];
        const price = quote?.price ?? row.lastClose;
        const pct = quote?.pct ?? row.lastPct;
        const nodeClose = row.nodeClose ?? held?.nodeClose ?? null;
        const nodePct = price != null && nodeClose ? price / nodeClose - 1 : null;
        const status = held ? (held.action === 'buy' ? 'buy' : 'hold') : targetSet.has(row.code) ? 'target' : 'none';
        return {
          rank: row.rank,
          code: row.code,
          name: row.name,
          score: row.score,
          pct,
          nodePct,
          status,
          prevRank: row.prevRank,
          currentRank: row.rank,
          isHeld: Boolean(held),
          theme: row.theme,
          stage: row.stage,
          reasonText: row.reasonText,
          factors: row.factors,
        };
      }),
    [coreBase, heldMap, quotes.data, targetSet],
  );

  const rankByCode = useMemo(() => new Map(coreRows.map((row) => [row.code, row.rank])), [coreRows]);
  const holdingNames = useMemo(() => {
    const map = new Map<string, string | null>();
    for (const strategy of Object.values(overview.data?.strategies ?? {})) {
      for (const holding of strategy.holdings) map.set(holding.code, holding.name);
    }
    return map;
  }, [overview.data]);
  // 持仓若已跌出评分池，仍要在全量排名里保留一行，否则“持有行始终可见”只是文案。
  const coreRowsWithHeld = useMemo<CoreRankRow[]>(() => {
    const codes = new Set(coreRows.map((row) => row.code));
    const extras: CoreRankRow[] = Array.from(heldMap.entries())
      .filter(([code]) => !codes.has(code))
      .map(([code, held]) => ({
        rank: held.todayRank,
        code,
        name: held.name ?? holdingNames.get(code) ?? null,
        score: null,
        pct: quotes.data?.quotes[code]?.pct ?? null,
        nodePct:
          quotes.data?.quotes[code]?.price != null && held.nodeClose
            ? quotes.data.quotes[code].price! / held.nodeClose - 1
            : null,
        status: held.action === 'buy' ? 'buy' : 'hold',
        prevRank: null,
        currentRank: held.todayRank,
        isHeld: true,
        theme: null,
        stage: '已跌出评分池',
        reasonText: '当前持仓不在当日可评分候选池；仍保留在账本中，下一节点按缓冲带规则处理。',
        factors: null,
      }));
    return [...coreRows, ...extras].sort((a, b) => (a.rank ?? 9999) - (b.rank ?? 9999) || a.code.localeCompare(b.code));
  }, [coreRows, heldMap, holdingNames, quotes.data]);
  const coreHeld = useMemo<CoreHeldRank[]>(
    () =>
      Array.from(heldMap.entries()).map(([code, held]) => ({
        code,
        name: held.name ?? holdingNames.get(code) ?? null,
        nodeRank: held.coreRank,
        todayRank: rankByCode.get(code) ?? held.todayRank,
        status: held.action === 'buy' ? 'buy' : 'hold',
      })),
    [heldMap, rankByCode, holdingNames],
  );
  const livePreviewActions = liveOn ? (liveRanking.data?.actions ?? null) : null;
  const corePreview = useMemo<RankingPreview | undefined>(() => {
    if (!livePreviewActions) return undefined;
    return {
      buy: livePreviewActions.buy.map((item) => ({
        code: item.code,
        name: item.name,
        extra: item.core_rank != null ? `#${item.core_rank}` : null,
      })),
      sell: livePreviewActions.sell.map((item) => ({
        code: item.code,
        name: item.name,
        extra: item.today_rank == null ? '掉出排名' : `#${item.today_rank}`,
      })),
      note: livePreviewActions.note,
    };
  }, [livePreviewActions]);

  const quoteAsOf = useMemo(() => {
    const quoteMap: Record<string, RealtimeQuote> = quotes.data?.quotes ?? {};
    const times = Object.values(quoteMap)
      .map((quote) => quote.time)
      .filter((time): time is string => Boolean(time))
      .sort();
    return times.length ? times[times.length - 1] : null;
  }, [quotes.data]);

  if (overview.isLoading) {
    return <Card size="small" loading />;
  }
  if (overview.error) {
    return <Alert type="error" showIcon message="策略总览加载失败" description={String(overview.error)} />;
  }
  if (!overview.data) {
    return <Alert type="warning" showIcon message="尚无策略数据" description="请先在数据任务页执行一键准备或重建策略实体。" />;
  }

  const data = overview.data;
  const coreEntry = new Map((data.strategies.core.holdings ?? []).map((holding) => [holding.code, holding.entry_date]));
  const defenseEntry = new Map((data.strategies.defense.holdings ?? []).map((holding) => [holding.code, holding.entry_date]));
  const nodeDate = liveOn
    ? (liveRanking.data?.last_node ?? live.data?.last_node ?? data.latest_node)
    : (data.strategies.core.latest_node ?? coreNode.data?.signal_date ?? data.latest_node);

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <TodayDashboard
        overview={data}
        live={live.data}
        quoteAsOf={quoteAsOf}
        refreshedAt={refreshStatus.data?.refreshed_at ?? refresh.data?.refreshed_at ?? null}
        refreshing={refreshing}
        onRefresh={() => refresh.mutate()}
        settled={latestSettled}
        daysLoading={days.isLoading}
      />
      <TodayOperationsCard
        overview={data}
        // 排名快照加载完成前不展示 60 秒轻量预演，避免两套动作短暂打架。
        live={liveOn && !liveRanking.data ? null : live.data}
        livePreview={livePreviewActions}
        defense={defense.data ?? null}
        updatedAt={overview.dataUpdatedAt}
      />
      <TodayHoldingsCard
        overview={data}
        ranks={rankByCode}
        defenseRanks={new Map((defense.data?.ranking ?? []).map((row) => [row.code, row.rank]))}
      />

      <Row gutter={[16, 16]}>
        {/* xl(1200) 起并列：多数笔记本 100% 缩放下视口约 1440–1600，旧 xxl 只有放大页面才并列。 */}
        <Col xs={24} xl={12}>
          <CoreRankingCard
            rows={coreRowsWithHeld}
            held={coreHeld}
            mode={liveOn ? 'live' : 'close'}
            asOf={liveOn ? (liveRanking.data?.as_of ?? live.data?.as_of ?? null) : closeDate}
            nodeDate={nodeDate}
            nextNode={liveRanking.data?.next_rebalance ?? live.data?.next_rebalance ?? data.next_node}
            rebalance={liveOn ? (liveRanking.data?.rebalance ?? live.data?.rebalance) : undefined}
            holdTop={liveRanking.data?.hold_top ?? live.data?.hold_top ?? 5}
            bufferRank={liveRanking.data?.buffer_rank ?? live.data?.buffer_rank ?? 15}
            preview={
              liveOn
                ? (corePreview ?? { buy: [], sell: [], note: '排名快照加载中' })
                : screen.data?.preview
            }
            heldLabel={data.preopen ? '换仓后持仓' : '当前持仓'}
            prevRankAvailable={
              liveOn ? Boolean(liveRanking.data?.prev_rank_available) : Boolean(screen.data?.prev_rank_available)
            }
            loading={liveOn ? liveRanking.isLoading : screen.isLoading}
            error={liveOn ? liveRanking.error : screen.error}
            entryDateByCode={coreEntry}
            progress={
              liveOn ? (
                <TodayRankingProgress
                  live={liveOn}
                  ranking={liveRanking.data}
                  rankingUpdatedAt={liveRanking.dataUpdatedAt}
                  refresh={refreshStatus.data}
                  refreshUpdatedAt={refreshStatus.dataUpdatedAt}
                  fetching={liveRanking.isFetching}
                />
              ) : undefined
            }
          />
        </Col>
        <Col xs={24} xl={12}>
          <DefenseRankingCard
            data={defense.data}
            quotes={defenseQuotes}
            currentHoldings={data.strategies.defense.holdings}
            currentState={data.strategies.defense.state.state}
            loading={defense.isLoading}
            error={defense.error}
            nodeDate={
              data.strategies.defense.latest_node ??
              data.strategies.defense.plan?.node_date ??
              data.strategies.defense.state.decision_date ??
              data.strategies.defense.state.node_date ??
              data.strategies.defense.state.date
            }
            nextNode={data.next_node}
            entryDateByCode={defenseEntry}
            heldLabel={data.preopen ? '换仓后持仓' : '当前持仓'}
            prevRankAvailable={Boolean(defense.data?.prev_rank_available)}
            round={defense.data?.round ?? null}
          />
        </Col>
      </Row>

    </Space>
  );
}
