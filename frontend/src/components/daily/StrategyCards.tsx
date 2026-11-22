import { Card, Col, Row, Space, Statistic, Tag, Tooltip, Typography } from 'antd';
import type { StrategyEntityHolding, StrategyEntityToday, StrategyIdKey, StrategyOverview } from '../../api/types';
import { fmtPct, fmtSignedPct, returnColor } from '../common/format';

const META: Record<StrategyIdKey, { label: string; color: string; rule: string }> = {
  core: { label: '原始策略', color: 'red', rule: '5 日节点 · top5 · 缓冲 15' },
  gated: { label: '年线限制', color: 'blue', rule: 'MA250 上方执行，下方现金' },
  defense: { label: '策略+防御', color: 'orange', rule: '风险日切 40/60 防御篮子' },
};

function stateTag(strategy: StrategyEntityToday) {
  if (strategy.state.state === 'cash') return <Tag color="red">空仓</Tag>;
  if (strategy.state.state === 'defense') return <Tag color="orange">防御中</Tag>;
  return <Tag color="green">正常</Tag>;
}

function reasonText(strategy: StrategyEntityToday, nextNode: string | null): string {
  const state = strategy.state;
  if (state.state === 'cash') return 'MA250 下方 · 现金 100%';
  if (state.state === 'defense') {
    const trigger = state.reason?.startsWith('defense_trigger=') ? state.reason.split('=')[1] : null;
    return `触发 ${trigger ?? '—'} · 锁到节点 ${state.node_date ?? '—'}`;
  }
  return `节点 ${state.node_date ?? '—'} · 下次检查 ${nextNode ?? '—'}`;
}

function rankText(holding: StrategyEntityHolding, currentRank: number | null | undefined) {
  if (holding.code === '511010') return '国债';
  const nodeRank = holding.node_rank ?? null;
  const current = currentRank ?? null;
  if (nodeRank != null && current != null) return `${nodeRank} → ${current}`;
  if (nodeRank != null) return `${nodeRank} → —`;
  if (current != null) return `— → ${current}`;
  return '—';
}

function rankColor(holding: StrategyEntityHolding, currentRank: number | null | undefined, isDefense: boolean) {
  if (holding.code === '511010') return 'default';
  if (currentRank == null) return 'red';
  if (isDefense) return currentRank <= 3 ? 'green' : 'orange';
  return currentRank <= 15 ? 'blue' : 'red';
}

function HoldingRow({
  holding,
  currentRank,
  isDefense,
  color,
}: {
  holding: StrategyEntityHolding;
  currentRank: number | null | undefined;
  isDefense: boolean;
  color: string;
}) {
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 6, minHeight: 24 }}>
      <Tag color={holding.code === '511010' ? 'orange' : color} style={{ marginInlineEnd: 0, minWidth: 60, textAlign: 'center' }}>
        {holding.code}
      </Tag>
      <Tooltip title={`${holding.name ?? holding.code} · 买入 ${holding.entry_date ?? '—'}`}>
        <Typography.Text ellipsis style={{ flex: 1, fontSize: 12 }}>
          {holding.name ?? '—'}
        </Typography.Text>
      </Tooltip>
      <Typography.Text type="secondary" style={{ width: 46, textAlign: 'right', fontSize: 12 }}>
        {fmtPct(holding.weight, 0)}
      </Typography.Text>
      <Tooltip title={isDefense ? '买入节点防御排名 → 今日防御排名' : '买入节点排名 → 今日排名'}>
        <Typography.Text
          style={{ width: 86, textAlign: 'right', fontSize: 12 }}
          type={rankColor(holding, currentRank, isDefense) === 'red' ? 'danger' : undefined}
        >
          {rankText(holding, currentRank)}
        </Typography.Text>
      </Tooltip>
    </div>
  );
}

function StrategyCard({
  id,
  strategy,
  nextNode,
  ranks,
  onSelect,
}: {
  id: StrategyIdKey;
  strategy: StrategyEntityToday;
  nextNode: string | null;
  ranks: Map<string, number | null>;
  onSelect: (id: StrategyIdKey) => void;
}) {
  const meta = META[id];
  const cumulative = strategy.latest_nav ? strategy.latest_nav.nav - 1 : null;
  const isCash = strategy.state.state === 'cash';
  const isDefense = id === 'defense' && strategy.state.state === 'defense';
  const action = strategy.action;
  const actionColor =
    action?.code === 'defense_trigger_pending'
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
      extra={<Typography.Text type="secondary" style={{ fontSize: 12 }}>{strategy.holdings.length} 只</Typography.Text>}
    >
      <Space direction="vertical" size={6} style={{ width: '100%' }}>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>{meta.rule}</Typography.Text>
        <Row gutter={8}>
          <Col span={8}>
            <Statistic
              title="今日"
              value={fmtSignedPct(isCash ? 0 : strategy.day_return)}
              valueStyle={{ color: returnColor(isCash ? 0 : strategy.day_return), fontSize: 18 }}
            />
          </Col>
          <Col span={8}>
            <Statistic
              title="本段"
              value={fmtSignedPct(isCash ? 0 : strategy.node_return)}
              valueStyle={{ color: returnColor(isCash ? 0 : strategy.node_return), fontSize: 18 }}
            />
          </Col>
          <Col span={8}>
            <Statistic
              title="累计"
              value={cumulative == null ? '—' : fmtPct(cumulative, 1)}
              valueStyle={{ color: returnColor(cumulative), fontSize: 18 }}
            />
          </Col>
        </Row>
        <div style={{ width: '100%' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 2 }}>
            <Typography.Text type="secondary" style={{ flex: 1, fontSize: 11 }}>当前选中</Typography.Text>
            <Typography.Text type="secondary" style={{ width: 46, textAlign: 'right', fontSize: 11 }}>权重</Typography.Text>
            <Typography.Text type="secondary" style={{ width: 86, textAlign: 'right', fontSize: 11 }}>
              {isDefense ? '节点→今日防御排名' : '节点→今日排名'}
            </Typography.Text>
          </div>
          {strategy.holdings.length > 0 ? (
            strategy.holdings.map((holding) => (
              <HoldingRow
                key={holding.code}
                holding={holding}
                currentRank={ranks.get(holding.code)}
                isDefense={isDefense}
                color={meta.color}
              />
            ))
          ) : (
            <Tag color={isCash ? 'default' : 'orange'}>{isCash ? '现金 100%' : '切换中 / 暂无持仓'}</Tag>
          )}
        </div>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {reasonText(strategy, nextNode)}
        </Typography.Text>
        {action && <Tag color={actionColor}>{action.label}</Tag>}
        <Typography.Text type="secondary" style={{ fontSize: 11 }}>
          累计截至 {strategy.nav_as_of ?? '—'} · 点击查看持仓与触发原因
        </Typography.Text>
      </Space>
    </Card>
  );
}

/** 三策略同屏状态卡：回答“三个策略今天分别是什么状态、赚亏多少”。 */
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
  const order: StrategyIdKey[] = ['core', 'gated', 'defense'];
  const defenseActive = overview.strategies.defense.state.state === 'defense';
  return (
    <Row gutter={[16, 16]}>
      {order.map((id) => (
        <Col xs={24} lg={8} key={id}>
          <StrategyCard
            id={id}
            strategy={overview.strategies[id]}
            nextNode={overview.next_node}
            ranks={id === 'defense' && defenseActive ? (defenseRanks ?? ranks ?? new Map()) : (ranks ?? new Map())}
            onSelect={onSelect}
          />
        </Col>
      ))}
    </Row>
  );
}
