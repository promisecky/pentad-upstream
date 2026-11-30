import { Card, Col, Grid, Row, Space, Statistic, Tag, Tooltip, Typography } from 'antd';
import type { StrategyEntityHolding, StrategyEntityToday, StrategyIdKey, StrategyOverview } from '../../api/types';
import { fmtPct, fmtSignedPct, returnColor } from '../common/format';

const META: Record<StrategyIdKey, { label: string; color: string; rule: string }> = {
  core: { label: '原始策略', color: 'red', rule: '5 日节点 · top5 · 缓冲 15' },
  gated: { label: '年线限制', color: 'blue', rule: 'MA250 上方执行，下方现金' },
  defense: { label: '策略+防御', color: 'orange', rule: '风险日切 40/60 防御篮子' },
};

const HOLDING_GRID = 'minmax(0,1fr) 38px 56px 56px 92px';

interface LiveInfo {
  isTrading: boolean;
  quoteAsOf: string | null;
  asOf: string;
}

function stateTag(strategy: StrategyEntityToday) {
  if (strategy.state.state === 'cash') return <Tag color="red">空仓</Tag>;
  if (strategy.state.state === 'defense') return <Tag color="orange">防御中</Tag>;
  return <Tag color="green">正常</Tag>;
}

function reasonText(strategy: StrategyEntityToday, nextNode: string | null): string {
  const state = strategy.state;
  const plan = strategy.plan;
  if (plan?.pending) {
    const moves = plan.buy.length > 0 || plan.sell.length > 0;
    return `当前账本 ${state.node_date ?? '—'} · 节点 ${plan.node_date} ${moves ? '待执行' : '已决策'}`;
  }
  if (state.state === 'cash') return 'MA250 下方 · 现金 100%';
  if (state.state === 'defense') {
    const trigger = state.reason?.startsWith('defense_trigger=') || state.reason?.startsWith('defense_node=')
      ? state.reason.split('=')[1]
      : null;
    return `防御自 ${trigger ?? '—'} · 下次复核 ${nextNode ?? '—'}`;
  }
  return `节点 ${state.node_date ?? '—'} · 下次检查 ${nextNode ?? '—'}`;
}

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
  holding: StrategyEntityToday['holdings'][number];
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
            {fmtPct(holding.weight, 0)}
          </Typography.Text>
        </div>
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginTop: 2, fontSize: 11, color: 'var(--pentad-muted)' }}>
          <span>
            今日{' '}
            <span style={{ color: returnColor(holding.day_return) }}>{fmtSignedPct(holding.day_return)}</span>
          </span>
          <span>
            贡献{' '}
            <span style={{ color: returnColor(holding.day_contribution) }}>
              {fmtSignedPct(holding.day_contribution)}
            </span>
          </span>
          <Tooltip title={rankTooltip(holding, currentRank, isDefense)}>
            <span>
              排名{' '}
              <span style={{ color: rankColor(holding, currentRank, isDefense) }}>
                {rankText(holding, currentRank)}
              </span>
              {delta && <span style={{ color: delta.color, marginLeft: 3 }}>{delta.text}</span>}
            </span>
          </Tooltip>
        </div>
      </div>
    );
  }
  return (
    <div
      style={{
        display: 'grid',
        gridTemplateColumns: HOLDING_GRID,
        gap: 6,
        alignItems: 'center',
        minHeight: 26,
      }}
    >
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
        {fmtPct(holding.weight, 0)}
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

function StrategyCard({
  id,
  strategy,
  nextNode,
  ranks,
  liveInfo,
  onSelect,
  compact,
}: {
  id: StrategyIdKey;
  strategy: StrategyEntityToday;
  nextNode: string | null;
  ranks: Map<string, number | null>;
  liveInfo: LiveInfo;
  onSelect: (id: StrategyIdKey) => void;
  compact: boolean;
}) {
  const meta = META[id];
  const isCash = strategy.state.state === 'cash';
  const isDefense = id === 'defense' && strategy.state.state === 'defense';
  const action = strategy.action;
  const live = Boolean(strategy.live);
  const quoteClock = liveInfo.quoteAsOf ? liveInfo.quoteAsOf.slice(11, 19) : null;
  const liveNote = live
    ? `${liveInfo.isTrading ? '盘中估算' : '今日现价估算（待结算）'}${quoteClock ? ` · 现价 ${quoteClock}` : ''} · 官方净值截至 ${liveInfo.asOf}`
    : null;
  const todayTip = live
    ? `按 ${liveInfo.quoteAsOf ?? '最新'} 现价与当前持仓权重估算；官方净值仍为 ${liveInfo.asOf} 收盘。下方每只 ETF 的贡献之和等于该值。`
    : '按当前持仓权重加权的今日涨跌；下方每只 ETF 的贡献之和等于该值。';
  const nodeTip = live
    ? `最近决策节点收盘至 ${liveInfo.quoteAsOf ?? '最新'} 现价；官方净值仍为 ${liveInfo.asOf} 收盘。`
    : '最近决策节点收盘至今；起点见右侧，持仓排名变动也从该节点算起。';
  let rankUp = 0;
  let rankDown = 0;
  let rankFlat = 0;
  let rankOut = 0;
  for (const holding of strategy.holdings) {
    if (holding.code === '511010') continue;
    const nodeRank = holding.node_rank ?? null;
    const currentRank = ranks.get(holding.code) ?? null;
    if (nodeRank == null && currentRank == null) continue;
    if (nodeRank != null && currentRank == null) {
      rankOut += 1;
    } else if (nodeRank != null && currentRank != null) {
      if (currentRank < nodeRank) rankUp += 1;
      else if (currentRank > nodeRank) rankDown += 1;
      else rankFlat += 1;
    }
  }
  const rankTotal = rankUp + rankDown + rankFlat + rankOut;
  const actionColor = action?.code === 'rebalance_pending' || action?.code === 'defense_rebalance_pending'
    ? 'gold'
    : action?.code === 'defense_trigger_pending'
      ? 'orange'
      : action?.code === 'cash'
        ? 'red'
        : action?.code.startsWith('defense')
          ? 'volcano'
          : 'green';
  return (
    <Card
      size="small"
      hoverable
      onClick={() => onSelect(id)}
      title={
        <Space size={8}>
          <Tag color={meta.color}>{meta.label}</Tag>
          {stateTag(strategy)}
        </Space>
      }
      extra={
        isCash || compact ? null : (
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {strategy.holdings.length} 只
          </Typography.Text>
        )
      }
    >
      <Space direction="vertical" size={6} style={{ width: '100%' }}>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>{meta.rule}</Typography.Text>
        <Row gutter={8}>
          <Col span={8}>
            <Statistic
              title={<Tooltip title={todayTip}><span>今日</span></Tooltip>}
              value={fmtSignedPct(isCash ? 0 : strategy.day_return)}
              valueStyle={{ color: returnColor(isCash ? 0 : strategy.day_return), fontSize: 20 }}
            />
          </Col>
          <Col span={8}>
            <Statistic
              title={<Tooltip title={nodeTip}><span>本段</span></Tooltip>}
              value={fmtSignedPct(isCash ? 0 : strategy.node_return)}
              valueStyle={{ color: returnColor(isCash ? 0 : strategy.node_return), fontSize: 20 }}
            />
          </Col>
          <Col span={8}>
            <Statistic
              title={<Tooltip title="本段收益的起算日：最近决策节点收盘。节点当天收盘完成卖出与买入。"><span>本段起点</span></Tooltip>}
              value={strategy.segment_start ?? '—'}
              valueStyle={{ fontSize: 15, fontWeight: 500 }}
            />
            <Typography.Text type="secondary" style={{ fontSize: 11 }}>
              {segmentDaysText(strategy.segment_days)}
            </Typography.Text>
          </Col>
        </Row>
        {liveNote && (
          <Typography.Text type="secondary" style={{ fontSize: 11 }}>
            {liveNote}
          </Typography.Text>
        )}
        <div style={{ width: '100%' }}>
          {!compact && (
            <div style={{ display: 'grid', gridTemplateColumns: HOLDING_GRID, gap: 6, marginBottom: 3 }}>
              <Typography.Text type="secondary" style={{ fontSize: 11 }}>当前持仓</Typography.Text>
              <Typography.Text type="secondary" style={{ fontSize: 11, textAlign: 'right' }}>权重</Typography.Text>
              <Typography.Text type="secondary" style={{ fontSize: 11, textAlign: 'right' }}>今日涨跌</Typography.Text>
              <Tooltip title="持仓权重 × 今日涨跌；各持仓贡献之和等于卡片上的今日收益。">
                <Typography.Text type="secondary" style={{ fontSize: 11, textAlign: 'right' }}>贡献</Typography.Text>
              </Tooltip>
              <Tooltip title="节点排名 → 今日排名；↑ 排名提升，↓ 排名下降。">
                <Typography.Text type="secondary" style={{ fontSize: 11, textAlign: 'right' }}>排名变动</Typography.Text>
              </Tooltip>
            </div>
          )}
          {strategy.holdings.length > 0 ? (
            strategy.holdings.map((holding) => (
              <HoldingRow
                key={holding.code}
                holding={holding}
                currentRank={ranks.get(holding.code)}
                isDefense={isDefense}
                color={meta.color}
                compact={compact}
              />
            ))
          ) : (
            <div style={{ padding: '6px 0' }}>
              <Tag color={isCash ? 'default' : 'orange'}>{isCash ? '现金 100%' : '切换中 / 暂无持仓'}</Tag>
              {isCash && (
                <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                  今日 0.00% · 本段 0.00%
                </Typography.Text>
              )}
            </div>
          )}
        </div>
        {rankTotal > 0 && (
          <Typography.Text type="secondary" style={{ fontSize: 11 }}>
            排名变动：
            <span style={{ color: 'var(--pentad-blue)' }}>↑{rankUp}</span> ·{' '}
            <span style={{ color: 'var(--pentad-orange)' }}>↓{rankDown}</span> · 持平{rankFlat}
            {rankOut > 0 && (
              <>
                {' '}· <span style={{ color: 'var(--pentad-up)' }}>跌出{rankOut}</span>
              </>
            )}
          </Typography.Text>
        )}
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {reasonText(strategy, nextNode)}
        </Typography.Text>
        {action && <Tag color={actionColor}>{action.label}</Tag>}
        <Typography.Text type="secondary" style={{ fontSize: 11 }}>
          点击查看持仓明细与触发原因
        </Typography.Text>
      </Space>
    </Card>
  );
}

/** 今日两套策略状态卡：回答“今天赚亏多少、谁贡献的、排名怎么变、本段从哪天开始”。 */
export default function StrategyCards({
  overview,
  ranks,
  defenseRanks,
  onSelect,
}: {
  overview: StrategyOverview;
  ranks?: Map<string, number | null>;
  defenseRanks?: Map<string, number | null>;
  onSelect: (id: StrategyIdKey) => void;
}) {
  // 今日页只保留两套可执行策略；年线限制仍保留在交易记录/对比页做历史基准。
  const order: StrategyIdKey[] = ['core', 'defense'];
  const defenseActive = overview.strategies.defense.state.state === 'defense';
  const screens = Grid.useBreakpoint();
  const compact = !screens.md;
  const liveInfo: LiveInfo = {
    isTrading: Boolean(overview.is_trading),
    quoteAsOf: overview.quote_as_of ?? null,
    asOf: overview.as_of,
  };
  return (
    <Row gutter={[16, 16]}>
      {order.map((id) => (
        <Col xs={24} lg={12} key={id}>
          <StrategyCard
            id={id}
            strategy={overview.strategies[id]}
            nextNode={overview.next_node}
            ranks={id === 'defense' && defenseActive ? (defenseRanks ?? ranks ?? new Map()) : (ranks ?? new Map())}
            liveInfo={liveInfo}
            onSelect={onSelect}
            compact={compact}
          />
        </Col>
      ))}
    </Row>
  );
}
