import { Card, Col, Grid, Row, Space, Statistic, Tag, Tooltip, Typography } from 'antd';
import type { StrategyEntityHolding, StrategyEntityToday, StrategyIdKey, StrategyOverview } from '../../api/types';
import { fmtPct, fmtSignedPct, returnColor, todayStr } from '../common/format';
import { STRATEGY_META } from './strategyMeta';

const HOLDING_GRID = 'minmax(0,1fr) 38px 56px 56px 92px';

function segmentDaysText(days: number | null | undefined): string {
  if (days == null) return '—';
  if (days <= 0) return '决策日收盘建仓';
  return `已运行 ${days} 个交易日`;
}

function rankText(holding: StrategyEntityHolding, currentRank: number | null | undefined) {
  if (holding.code === '511010') return '国债';
  const nodeRank = holding.node_rank ?? null;
  const current = currentRank ?? null;
  if (nodeRank != null && current != null) return `${nodeRank}→${current}`;
  if (nodeRank != null) return `${nodeRank}→—`;
  if (current != null) return `—→${current}`;
  return '—';
}

function rankDelta(holding: StrategyEntityHolding, currentRank: number | null | undefined) {
  if (holding.code === '511010') return null;
  const nodeRank = holding.node_rank ?? null;
  if (nodeRank == null || currentRank == null) return null;
  const diff = currentRank - nodeRank;
  if (diff === 0) return { text: '持平', color: undefined };
  return diff < 0
    ? { text: `↑${-diff}`, color: 'var(--pentad-blue)' }
    : { text: `↓${diff}`, color: 'var(--pentad-orange)' };
}

function rankColor(holding: StrategyEntityHolding, currentRank: number | null | undefined, isDefense: boolean) {
  if (holding.code === '511010') return 'var(--pentad-muted)';
  if (currentRank == null) return 'var(--pentad-up)';
  if (isDefense) return currentRank <= 3 ? 'var(--pentad-down)' : 'var(--pentad-orange)';
  return currentRank <= 15 ? 'var(--pentad-blue)' : 'var(--pentad-up)';
}

function rankTooltip(holding: StrategyEntityHolding, currentRank: number | null | undefined, isDefense: boolean) {
  if (holding.code === '511010') return '国债，不参与权益排名';
  const label = isDefense ? '防御排名' : '策略排名';
  const nodeRank = holding.node_rank ?? null;
  const current = currentRank ?? null;
  if (nodeRank == null && current == null) return `暂无${label}`;
  if (nodeRank == null) return `今日${label}第 ${current} 名`;
  if (current == null) return `买入节点${label}第 ${nodeRank} 名，当前已跌出排名池`;
  const diff = current - nodeRank;
  const move = diff === 0 ? '排名持平' : diff < 0 ? `上升 ${-diff} 位` : `下降 ${diff} 位`;
  return `买入节点${label}第 ${nodeRank} 名 → 今日第 ${current} 名，${move}`;
}

function HoldingRow({
  holding,
  currentRank,
  isDefense,
  color,
  compact,
}: {
  holding: StrategyEntityHolding & {
    day_return: number | null;
    day_contribution?: number | null;
  };
  currentRank: number | null | undefined;
  isDefense: boolean;
  color: string;
  compact: boolean;
}) {
  const delta = rankDelta(holding, currentRank);
  if (compact) {
    return (
      <div style={{ padding: '7px 0', borderTop: '1px solid var(--pentad-border)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, minWidth: 0 }}>
          <Tag
            color={holding.code === '511010' ? 'orange' : color}
            style={{ marginInlineEnd: 0, minWidth: 58, textAlign: 'center', fontSize: 11 }}
          >
            {holding.code}
          </Tag>
          <Typography.Text ellipsis style={{ flex: 1, minWidth: 0, fontSize: 12 }}>
            {holding.name ?? '—'}
          </Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 11 }}>
            {fmtPct(holding.weight, 1)}
          </Typography.Text>
        </div>
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginTop: 2, fontSize: 11, color: 'var(--pentad-muted)' }}>
          <span>
            今日 <span style={{ color: returnColor(holding.day_return) }}>{fmtSignedPct(holding.day_return)}</span>
          </span>
          <span>
            贡献{' '}
            <span style={{ color: returnColor(holding.day_contribution) }}>{fmtSignedPct(holding.day_contribution)}</span>
          </span>
          <Tooltip title={rankTooltip(holding, currentRank, isDefense)}>
            <span>
              排名 <span style={{ color: rankColor(holding, currentRank, isDefense) }}>{rankText(holding, currentRank)}</span>
              {delta && <span style={{ color: delta.color, marginLeft: 3 }}>{delta.text}</span>}
            </span>
          </Tooltip>
        </div>
      </div>
    );
  }
  return (
    <div style={{ display: 'grid', gridTemplateColumns: HOLDING_GRID, gap: 6, alignItems: 'center', minHeight: 26 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 4, minWidth: 0 }}>
        <Tag
          color={holding.code === '511010' ? 'orange' : color}
          style={{ marginInlineEnd: 0, minWidth: 58, textAlign: 'center', fontSize: 11 }}
        >
          {holding.code}
        </Tag>
        <Tooltip title={`${holding.name ?? holding.code} · 买入 ${holding.entry_date ?? '—'}`}>
          <Typography.Text ellipsis style={{ minWidth: 0, fontSize: 12 }}>
            {holding.name ?? '—'}
          </Typography.Text>
        </Tooltip>
      </div>
      <Typography.Text type="secondary" style={{ textAlign: 'right', fontSize: 11 }}>
        {fmtPct(holding.weight, 1)}
      </Typography.Text>
      <span style={{ textAlign: 'right', fontSize: 12, color: returnColor(holding.day_return) }}>
        {fmtSignedPct(holding.day_return)}
      </span>
      <span style={{ textAlign: 'right', fontSize: 12, color: returnColor(holding.day_contribution) }}>
        {fmtSignedPct(holding.day_contribution)}
      </span>
      <Tooltip title={rankTooltip(holding, currentRank, isDefense)}>
        <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'flex-end', gap: 3 }}>
          <span style={{ fontSize: 12, color: rankColor(holding, currentRank, isDefense) }}>
            {rankText(holding, currentRank)}
          </span>
          {delta && <span style={{ fontSize: 10, color: delta.color }}>{delta.text}</span>}
        </div>
      </Tooltip>
    </div>
  );
}

function HoldingsColumn({
  id,
  strategy,
  ranks,
  isDefense,
  compact,
  liveInfo,
  collapsed = false,
}: {
  id: StrategyIdKey;
  strategy: StrategyEntityToday;
  ranks: Map<string, number | null>;
  isDefense: boolean;
  compact: boolean;
  liveInfo: { isTrading: boolean; quoteAsOf: string | null; asOf: string };
  collapsed?: boolean;
}) {
  const meta = STRATEGY_META[id];
  if (collapsed) {
    return (
      <div>
        <Space size={8} wrap>
          <Tag color={meta.color}>{meta.label}</Tag>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>正常期沿用进攻策略</Typography.Text>
        </Space>
        <Typography.Text type="secondary" style={{ display: 'block', fontSize: 12, marginTop: 8 }}>
          持仓与收益和进攻策略一致；触发防御后在这里单独展示防御篮子。
        </Typography.Text>
      </div>
    );
  }
  const isCash = strategy.state.state === 'cash';
  const usingToday = strategy.today_holdings != null;
  const holdings = strategy.today_holdings ?? strategy.holdings;
  const dayReturn = usingToday ? strategy.today_day_return : strategy.day_return;
  const nodeReturn = usingToday ? strategy.today_node_return : strategy.node_return;
  const live = Boolean(strategy.live);
  const quoteClock = liveInfo.quoteAsOf ? liveInfo.quoteAsOf.slice(11, 19) : null;
  const liveNote = live
    ? `${liveInfo.isTrading ? '盘中估算' : '今日现价估算（待结算）'}${quoteClock ? ` · 现价 ${quoteClock}` : ''} · 官方净值截至 ${liveInfo.asOf}`
    : null;
  const todayTip = usingToday
    ? `按 ${liveInfo.asOf} 当日盘中持仓（收盘调仓前）的涨跌加权；下方每只 ETF 的贡献之和等于该值，收盘后的节点调仓见上方操作卡。`
    : live
      ? `按 ${liveInfo.quoteAsOf ?? '最新'} 现价与当前持仓权重估算；官方净值仍为 ${liveInfo.asOf} 收盘。下方每只 ETF 的贡献之和等于该值。`
      : '按当前持仓权重加权的今日涨跌；下方每只 ETF 的贡献之和等于该值。';
  const nodeTip = usingToday
    ? `当日盘中持仓的最近决策节点收盘至 ${liveInfo.asOf} 收盘；收盘后的节点调仓见上方操作卡。`
    : live
      ? `最近决策节点收盘至 ${liveInfo.quoteAsOf ?? '最新'} 现价；官方净值仍为 ${liveInfo.asOf} 收盘。`
      : '最近决策节点收盘至今；起点见右侧，持仓排名变动也从该节点算起。';
  let rankUp = 0;
  let rankDown = 0;
  let rankFlat = 0;
  let rankOut = 0;
  for (const holding of holdings) {
    if (holding.code === '511010') continue;
    const nodeRank = holding.node_rank ?? null;
    const currentRank = ranks.get(holding.code) ?? null;
    if (nodeRank == null && currentRank == null) continue;
    if (nodeRank != null && currentRank == null) rankOut += 1;
    else if (nodeRank != null && currentRank != null) {
      if (currentRank < nodeRank) rankUp += 1;
      else if (currentRank > nodeRank) rankDown += 1;
      else rankFlat += 1;
    }
  }
  const rankTotal = rankUp + rankDown + rankFlat + rankOut;

  return (
    <div>
      <Space size={8} wrap>
        <Tag color={meta.color}>{meta.label}</Tag>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {holdings.length} 只
        </Typography.Text>
      </Space>
      <Row gutter={8} style={{ marginTop: 8 }}>
        <Col xs={24} sm={8}>
          <Statistic
            title={<Tooltip title={todayTip}><span>今日</span></Tooltip>}
            value={fmtSignedPct(isCash ? 0 : dayReturn)}
            valueStyle={{ color: returnColor(isCash ? 0 : dayReturn), fontSize: 20 }}
          />
        </Col>
        <Col xs={24} sm={8}>
          <Statistic
            title={<Tooltip title={nodeTip}><span>本段</span></Tooltip>}
            value={fmtSignedPct(isCash ? 0 : nodeReturn)}
            valueStyle={{ color: returnColor(isCash ? 0 : nodeReturn), fontSize: 20 }}
          />
        </Col>
        <Col xs={24} sm={8}>
          <Statistic
            title={<Tooltip title="本段收益的起算日：最近决策节点收盘。"><span>本段起点</span></Tooltip>}
            value={strategy.segment_start ?? '—'}
            valueStyle={{ fontSize: 15, fontWeight: 500 }}
          />
          <Typography.Text type="secondary" style={{ fontSize: 11 }}>
            {segmentDaysText(strategy.segment_days)}
          </Typography.Text>
        </Col>
      </Row>
      {liveNote && (
        <Typography.Text type="secondary" style={{ display: 'block', fontSize: 11, marginTop: 2 }}>
          {liveNote}
        </Typography.Text>
      )}

      {holdings.length > 0 ? (
        <>
          {!compact && (
            <div style={{ display: 'grid', gridTemplateColumns: HOLDING_GRID, gap: 6, marginTop: 10, marginBottom: 3 }}>
              <Typography.Text type="secondary" style={{ fontSize: 11 }}>持仓</Typography.Text>
              <Typography.Text type="secondary" style={{ fontSize: 11, textAlign: 'right' }}>权重</Typography.Text>
              <Typography.Text type="secondary" style={{ fontSize: 11, textAlign: 'right' }}>今日涨跌</Typography.Text>
              <Tooltip title="持仓权重 × 今日涨跌；各持仓贡献之和等于上方的今日收益。">
                <Typography.Text type="secondary" style={{ fontSize: 11, textAlign: 'right' }}>贡献</Typography.Text>
              </Tooltip>
              <Tooltip title="节点排名 → 今日排名；↑ 排名提升，↓ 排名下降。">
                <Typography.Text type="secondary" style={{ fontSize: 11, textAlign: 'right' }}>排名变动</Typography.Text>
              </Tooltip>
            </div>
          )}
          {holdings.map((holding) => (
            <HoldingRow
              key={holding.code}
              holding={holding}
              currentRank={ranks.get(holding.code)}
              isDefense={isDefense}
              color={meta.color}
              compact={compact}
            />
          ))}
        </>
      ) : (
        <div style={{ padding: '8px 0' }}>
          <Tag color={isCash ? 'default' : 'orange'}>{isCash ? '现金 100%' : '切换中 / 暂无持仓'}</Tag>
        </div>
      )}

      {rankTotal > 0 && (
        <Typography.Text type="secondary" style={{ display: 'block', fontSize: 11, marginTop: 6 }}>
          排名变动：<span style={{ color: 'var(--pentad-blue)' }}>↑{rankUp}</span> ·{' '}
          <span style={{ color: 'var(--pentad-orange)' }}>↓{rankDown}</span> · 持平{rankFlat}
          {rankOut > 0 && (
            <>
              {' '}· <span style={{ color: 'var(--pentad-up)' }}>跌出{rankOut}</span>
            </>
          )}
        </Typography.Text>
      )}
    </div>
  );
}

/** 当前持仓：只放账本持仓、收益和持仓贡献；操作/计划在上一张卡。 */
export default function TodayHoldingsCard({
  overview,
  ranks,
  defenseRanks,
}: {
  overview: StrategyOverview;
  ranks?: Map<string, number | null>;
  defenseRanks?: Map<string, number | null>;
}) {
  const screens = Grid.useBreakpoint();
  const compact = !screens.md;
  const defenseActive = overview.strategies.defense.state.state === 'defense';
  const pending = Boolean(
    overview.strategies.core.plan?.pending || overview.strategies.defense.plan?.pending,
  );
  const todayBasis = Boolean(
    overview.strategies.core.today_holdings != null || overview.strategies.defense.today_holdings != null,
  );
  const preopen = Boolean(overview.preopen);
  const previousSession = preopen && overview.as_of !== todayStr();
  const liveInfo = {
    isTrading: Boolean(overview.is_trading),
    quoteAsOf: overview.quote_as_of ?? null,
    asOf: overview.as_of,
  };
  const order: StrategyIdKey[] = ['core', 'defense'];
  return (
    <Card
      size="small"
      title={previousSession ? `${overview.as_of} 收盘持仓（换仓前）` : '今日持仓'}
      extra={
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          收益截至 {overview.as_of} · {overview.is_trading ? '盘中估算' : '收盘'}
          {previousSession ? '（下一交易日开盘前）' : ''}
          {todayBasis
            ? previousSession
              ? ' · 收盘调仓前持仓'
              : ' · 今日盘中持仓（收盘调仓前）'
            : pending
              ? ' · 账本口径，节点目标见操作卡'
              : ''}
        </Typography.Text>
      }
    >
      <Row gutter={[20, 16]}>
        {order.map((id) => (
          <Col xs={24} lg={12} key={id}>
            <HoldingsColumn
              id={id}
              strategy={overview.strategies[id]}
              ranks={id === 'defense' && defenseActive ? (defenseRanks ?? ranks ?? new Map()) : (ranks ?? new Map())}
              isDefense={id === 'defense' && defenseActive}
              compact={compact}
              liveInfo={liveInfo}
              collapsed={
                id === 'defense' &&
                overview.strategies.defense.state.state === 'normal' &&
                !overview.strategies.defense.plan?.pending
              }
            />
          </Col>
        ))}
      </Row>
      {todayBasis && (
        <Typography.Text type="secondary" style={{ display: 'block', fontSize: 11, marginTop: 10 }}>
          收盘后已按 {overview.latest_node ?? '最近'} 节点调仓；新持仓下一交易日开盘生效，节点动作见「今日操作与计划」。
        </Typography.Text>
      )}
    </Card>
  );
}
