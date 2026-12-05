import { Alert, Card, Col, Row, Space } from 'antd';
import { useEffect, useMemo, useState } from 'react';
import type { CoreFactor, DailyRow, RealtimeQuote, StrategyIdKey } from '../../api/types';
import {
  useDailyCore,
  useDailyDays,
  useDailyLive,
  useDailyLiveRanking,
  useDailyScreen,
  useLiveRefreshStatus,
  useMacroLiveSummary,
  useDefenseBasket,
  useRefreshDailyLive,
  useStrategyOverview,
} from '../../hooks/useDailyPick';
import { useQuotes } from '../../hooks/useQuotes';
import { todayStr } from '../common/format';
import CoreRankingCard, { type CoreHeldRank, type CoreRankRow } from './CoreRankingCard';
import DefenseRankingCard from './DefenseRankingCard';
import LiveStatusBar from './LiveStatusBar';
import MacroBar from './MacroBar';
import MarketTemperature from './MarketTemperature';
import StrategyCards from './StrategyCards';
import StrategyDetailDrawer from './StrategyDetailDrawer';
import TodayActions from './TodayActions';

interface HeldRef {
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
  nodeRank: number | null;
  lastClose: number | null;
  lastPct: number | null;
  theme: string | null;
  stage: string | null;
  reasonText: string | null;
  factors: CoreFactor[] | null;
}

/**
 * 今日实时看板：时钟/交易状态 + 宏观 + 原始/防御两套策略 + 市场温度 + 原始/防御排名 + 持仓对照 + K 线。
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
  const macroLive = useMacroLiveSummary(15000, liveOn);
  const defense = useDefenseBasket(liveOn ? 60_000 : undefined);
  const refresh = useRefreshDailyLive();
  const refreshStatus = useLiveRefreshStatus();
  const refreshing = refresh.isPending || refreshStatus.data?.state === 'running';

  const [drawer, setDrawer] = useState<StrategyIdKey | null>(null);

  const defenseExcluded = useMemo(() => {
    const codes = new Set<string>();
    for (const code of screen.data?.defense_excluded ?? []) codes.add(code);
    for (const code of liveRanking.data?.excluded ?? []) codes.add(code);
    for (const code of live.data?.defense_excluded ?? []) codes.add(code);
    return codes;
  }, [screen.data, liveRanking.data, live.data]);

  const coreBase = useMemo<CoreBase[]>(() => {
    const liveRows = liveRanking.data?.rows ?? [];
    if (liveOn && liveRows.length > 0) {
      return liveRows
        .filter((row) => row.core8_rank != null && !defenseExcluded.has(row.code))
        .map((row) => ({
          rank: row.core8_rank as number,
          code: row.code,
          name: row.name,
          score: row.core8_score,
          nodeClose: row.node_close ?? null,
          nodeRank: row.node_rank ?? null,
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
        .filter((row) => !defenseExcluded.has(row.code))
        .map((row) => ({
          rank: row.rank,
          code: row.code,
          name: row.name,
          score: row.score,
          nodeClose: row.node_close ?? null,
          nodeRank: null,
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
      .filter((row) => row.core8_rank != null && !defenseExcluded.has(row.code))
      .map((row) => ({
        rank: row.core8_rank as number,
        code: row.code,
        name: row.name,
        score: row.core8_score,
        nodeClose: row.node_close ?? null,
        nodeRank: null,
        lastClose: row.last_close ?? null,
        lastPct: row.last_pct ?? null,
        theme: row.theme,
        stage: row.stage_text,
        reasonText: row.reason_text,
        factors: row.core_factors,
      }))
      .sort((a, b) => a.rank - b.rank);
  }, [liveOn, liveRanking.data, live.data, screen.data, defenseExcluded]);

  const heldMap = useMemo(() => {
    const map = new Map<string, HeldRef>();
    if (liveOn) {
      for (const holding of live.data?.held ?? []) {
        map.set(holding.code, {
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
          coreRank: holding.node_rank ?? null,
          action: holding.action ?? 'hold',
          nodeClose: null,
          todayRank: null,
        });
      }
    }
    return map;
  }, [liveOn, live.data, overview.data]);

  const targetSet = useMemo(() => {
    if (liveOn) return new Set((live.data?.picks?.core ?? []).map((pick) => pick.code));
    return new Set((coreNode.data?.holdings ?? []).map((holding) => holding.code));
  }, [liveOn, live.data, coreNode.data]);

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
          nodeRank: row.nodeRank ?? held?.coreRank ?? null,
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
      .filter(([code]) => !codes.has(code) && !defenseExcluded.has(code))
      .map(([code, held]) => ({
        rank: held.todayRank,
        code,
        name: holdingNames.get(code) ?? null,
        score: null,
        pct: quotes.data?.quotes[code]?.pct ?? null,
        nodePct:
          quotes.data?.quotes[code]?.price != null && held.nodeClose
            ? quotes.data.quotes[code].price! / held.nodeClose - 1
            : null,
        status: held.action === 'buy' ? 'buy' : 'hold',
        nodeRank: held.coreRank,
        theme: null,
        stage: '已跌出评分池',
        reasonText: '当前持仓不在当日可评分候选池；仍保留在账本中，下一节点按缓冲带规则处理。',
        factors: null,
      }));
    return [...coreRows, ...extras].sort((a, b) => (a.rank ?? 9999) - (b.rank ?? 9999) || a.code.localeCompare(b.code));
  }, [coreRows, heldMap, holdingNames, quotes.data, defenseExcluded]);
  const coreHeld = useMemo<CoreHeldRank[]>(
    () =>
      Array.from(heldMap.entries()).map(([code, held]) => ({
        code,
        name: holdingNames.get(code) ?? null,
        nodeRank: held.coreRank,
        todayRank: rankByCode.get(code) ?? held.todayRank,
        status: held.action === 'buy' ? 'buy' : 'hold',
      })),
    [heldMap, rankByCode, holdingNames],
  );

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
  const nodeDate = liveOn ? (live.data?.last_node ?? data.latest_node) : (coreNode.data?.signal_date ?? data.latest_node);

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <LiveStatusBar
        overview={data}
        live={live.data}
        quoteAsOf={quoteAsOf}
        refreshedAt={refreshStatus.data?.refreshed_at ?? refresh.data?.refreshed_at ?? null}
        refreshing={refreshing}
        onRefresh={() => refresh.mutate()}
      />
      <MacroBar overview={data} />
      <TodayActions overview={data} live={live.data} />
      <StrategyCards
        overview={data}
        ranks={rankByCode}
        defenseRanks={new Map((defense.data?.ranking ?? []).map((row) => [row.code, row.rank]))}
        onSelect={setDrawer}
      />
      <MarketTemperature
        point={liveOn ? macroLive.data : undefined}
        settled={latestSettled}
        live={liveOn}
        loading={liveOn ? macroLive.isLoading || macroLive.isFetching : days.isLoading}
      />

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={13}>
          <CoreRankingCard
            rows={coreRowsWithHeld}
            held={coreHeld}
            mode={liveOn ? 'live' : 'close'}
            asOf={liveOn ? (live.data?.as_of ?? null) : closeDate}
            nodeDate={nodeDate}
            nextNode={live.data?.next_rebalance ?? data.next_node}
            rebalance={liveOn ? live.data?.rebalance : undefined}
            holdTop={live.data?.hold_top ?? 5}
            bufferRank={live.data?.buffer_rank ?? 15}
            loading={liveOn ? liveRanking.isLoading : screen.isLoading}
            error={liveOn ? liveRanking.error : screen.error}
            entryDateByCode={coreEntry}
          />
        </Col>
        <Col xs={24} xl={11}>
          <DefenseRankingCard
            data={defense.data}
            quotes={quotes.data?.quotes}
            currentHoldings={data.strategies.defense.holdings}
            currentState={data.strategies.defense.state.state}
            loading={defense.isLoading}
            error={defense.error}
            nodeDate={data.strategies.defense.state.date}
            entryDateByCode={defenseEntry}
          />
        </Col>
      </Row>

      <StrategyDetailDrawer id={drawer} overview={data} onClose={() => setDrawer(null)} />
    </Space>
  );
}
