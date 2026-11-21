import { Alert, Card, Col, Row, Segmented, Space, Tag, Typography } from 'antd';
import { useMemo, useState } from 'react';
import type { LiveHeldPick, TodayTopPick } from '../../api/types';
import {
  useDailyCore,
  useDailyDays,
  useDefenseBasket,
  useDailyLive,
  useDailyScreen,
} from '../../hooks/useDailyPick';
import { useQuotes } from '../../hooks/useQuotes';
import { todayStr } from '../common/format';
import HoldingCard from './HoldingCard';
import LiveKlinePanel from './LiveKlinePanel';
import { HOLD_BUFFER_RANK, HOLD_TOP, TODAY_TOP_N } from './rankBounds';
import TopRankCard from './TopRankCard';
import DefensePanel from './DefensePanel';

type StrategyKey = 'core' | 'gated' | 'defense';

function initialStrategy(): StrategyKey {
  const value = new URLSearchParams(window.location.search).get('strategy');
  return value === 'gated' || value === 'defense' ? value : 'core';
}

/**
 * 今日: 上部双卡(TOP 对照 + 当前持仓) → K线面板。
 * 盘中左卡用实时排名; 收盘后实时预演让位正式记录, 左卡改用当日收盘快照的策略排名。
 */
export default function TodayPanel() {
  const today = todayStr();
  const [strategy, setStrategy] = useState<StrategyKey>(initialStrategy);
  const defense = useDefenseBasket();
  const live = useDailyLive();
  const liveOn = Boolean(live.data?.live);
  const core = useDailyCore(liveOn ? undefined : today);

  const days = useDailyDays();
  const latest = useMemo(() => {
    const rows = days.data ?? [];
    return [...rows].reverse().find((d) => (d.scored ?? 0) > 0 && d.signal_date <= today);
  }, [days.data, today]);
  const screen = useDailyScreen(!liveOn ? latest?.signal_date : undefined);

  /** 收盘快照日的策略排名(升序), 用于左卡 TOP 名单和持仓的「今日名次」。 */
  const closeRanked = useMemo(() => {
    const ranked = (screen.data?.rows ?? []).flatMap((r) =>
      r.core8_rank == null
        ? []
        : [{ code: r.code, name: r.name, rank: r.core8_rank, score: r.core8_score ?? 0, node_close: r.node_close ?? null }],
    );
    return ranked.sort((a, b) => a.rank - b.rank);
  }, [screen.data]);
  const closeRankByCode = useMemo(() => new Map(closeRanked.map((r) => [r.code, r.rank])), [closeRanked]);
  const closeTop = useMemo<TodayTopPick[]>(
    () =>
      closeRanked
        .slice(0, TODAY_TOP_N)
        .map(({ rank, code, name, score, node_close }) => ({ rank, code, name, score, node_close })),
    [closeRanked],
  );

  const picks = useMemo(() => (liveOn ? (live.data?.picks?.core ?? []) : []), [liveOn, live.data]);
  const held: LiveHeldPick[] = useMemo(
    () =>
      liveOn
        ? (live.data?.held ?? [])
        : (core.data?.holdings ?? []).map((p) => ({
            code: p.code,
            name: p.name,
            core_rank: p.core_rank,
            core_score: p.core_score,
            action: p.action === 'buy' ? 'buy' : 'hold',
            node_close: p.node_close ?? null,
            today_rank: closeRankByCode.get(p.code) ?? null,
          })),
    [liveOn, live.data, core.data, closeRankByCode],
  );
  const targetCodes = useMemo(
    () => new Set((liveOn ? picks : (core.data?.holdings ?? [])).map((p) => p.code)),
    [liveOn, picks, core.data],
  );

  const topRows = useMemo<TodayTopPick[]>(
    () => (liveOn ? (live.data?.today_top ?? []) : closeTop),
    [liveOn, live.data, closeTop],
  );
  // 收盘模式下只要知道快照日就先立起左卡(加载态): 等 3.5MB 排名返回再渲染会让右卡先满宽再被挤开。
  const showTop = liveOn ? Boolean(live.data) : Boolean(latest);
  const topLoading = !liveOn && Boolean(latest) && screen.isLoading;
  const holdTop = live.data?.hold_top ?? HOLD_TOP;
  const bufferRank = live.data?.buffer_rank ?? HOLD_BUFFER_RANK;

  const [selected, setSelected] = useState<string | null>(null);
  const selectedCode = selected ?? picks[0]?.code ?? held[0]?.code ?? topRows[0]?.code ?? null;

  const quoteCodes = useMemo(
    () => Array.from(new Set([...picks.map((p) => p.code), ...held.map((h) => h.code), ...topRows.map((t) => t.code)])),
    [picks, held, topRows],
  );
  const quotes = useQuotes(quoteCodes, quoteCodes.length > 0);

  const strategyBar = (
    <Card size="small">
      <Space wrap align="center">
        <Typography.Text strong>策略视图</Typography.Text>
        <Segmented
          size="small"
          value={strategy}
          onChange={(v) => setStrategy(v as StrategyKey)}
          options={[
            { label: '原始策略', value: 'core' },
            { label: '年线限制', value: 'gated' },
            { label: '策略+防御', value: 'defense' },
          ]}
        />
        {strategy === 'gated' && (
          <Tag color={defense.data?.hs300_below_ma250 ? 'red' : 'green'}>
            {defense.data?.hs300_below_ma250 ? 'MA250 下方 · 空仓' : 'MA250 上方 · 执行'}
          </Tag>
        )}
        {strategy === 'defense' && (
          <Tag color={defense.data?.risk ? 'orange' : 'green'}>
            {defense.data?.risk ? '防御中 · 40/60' : '正常 · 沿用原始'}
          </Tag>
        )}
      </Space>
    </Card>
  );

  if (strategy === 'gated' && defense.data?.hs300_below_ma250) {
    return (
      <Space direction="vertical" size={16} style={{ width: '100%' }}>
        {strategyBar}
        <Alert
          type="error"
          showIcon
          message="年线限制：MA250 下方 · 空仓"
          description="当前不持有 ETF，也不执行买入计划；等待沪深300 回到 MA250 上方。"
        />
      </Space>
    );
  }

  if (strategy === 'defense' && defense.data?.risk) {
    return (
      <Space direction="vertical" size={16} style={{ width: '100%' }}>
        {strategyBar}
        <DefensePanel />
      </Space>
    );
  }

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      {strategyBar}
      {!liveOn && live.data?.reason && (
        <Alert type="info" showIcon message={`盘中预演未开启（${live.data.reason}），左卡使用最近收盘快照。`} />
      )}

      <Row gutter={[16, 16]}>
        {showTop && (
          <Col xs={24} lg={12}>
            <TopRankCard
              mode={liveOn ? 'live' : 'close'}
              top={topRows}
              held={held}
              quotes={quotes.data?.quotes}
              holdTop={holdTop}
              bufferRank={bufferRank}
              asOf={live.data?.as_of}
              snapshotDate={latest?.signal_date}
              nodeDate={liveOn ? live.data?.last_node : core.data?.signal_date}
              rebalance={live.data?.rebalance}
              nextRebalance={live.data?.next_rebalance}
              loading={topLoading}
              onSelect={setSelected}
            />
          </Col>
        )}
        <Col xs={24} lg={showTop ? 12 : 24}>
          <HoldingCard
            held={held}
            targetCodes={targetCodes}
            nodeLabel={liveOn ? live.data?.last_node : core.data?.signal_date}
            quotes={quotes.data?.quotes}
            rankBounds={{ holdTop, bufferRank }}
            onSelect={setSelected}
          />
        </Col>
      </Row>

      {selectedCode && (
        <LiveKlinePanel
          code={selectedCode}
          asOf={live.data?.as_of ?? null}
          nodeDate={liveOn ? (live.data?.last_node ?? null) : (core.data?.signal_date ?? null)}
          live={liveOn}
        />
      )}

    </Space>
  );
}
