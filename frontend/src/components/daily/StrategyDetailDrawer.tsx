import { Drawer, Grid, Space, Table, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import type { StrategyEntityHolding, StrategyIdKey, StrategyOverview } from '../../api/types';
import { useDefenseBasket, useStrategyEvents } from '../../hooks/useDailyPick';
import { fmtPct, fmtSignedPct, returnColor } from '../common/format';
import { codeColumn, nameColumn } from './linkColumns';

const LABEL: Record<StrategyIdKey, string> = {
  core: '原始策略',
  gated: '年线限制',
  defense: '策略+防御',
};

function stateTag(overview: StrategyOverview, id: StrategyIdKey) {
  const state = overview.strategies[id].state.state;
  if (state === 'cash') return <Tag color="red">空仓</Tag>;
  if (state === 'defense') return <Tag color="orange">防御中</Tag>;
  return <Tag color="green">正常</Tag>;
}

const holdingColumns: ColumnsType<StrategyEntityHolding & {
  last_price?: number | null;
  day_return?: number | null;
  node_return?: number | null;
  entry_return?: number | null;
}> = [
  codeColumn(84),
  nameColumn(138),
  { title: '权重', dataIndex: 'weight', width: 76, align: 'right', render: (v: number) => fmtPct(v, 1) },
  { title: '买入日', dataIndex: 'entry_date', width: 104, render: (v: string | null) => v ?? '—' },
  {
    title: '今日',
    dataIndex: 'day_return',
    width: 82,
    align: 'right',
    render: (v: number | null | undefined) => <span style={{ color: returnColor(v) }}>{fmtSignedPct(v)}</span>,
  },
  {
    title: '本段',
    dataIndex: 'node_return',
    width: 82,
    align: 'right',
    render: (v: number | null | undefined) => <span style={{ color: returnColor(v) }}>{fmtSignedPct(v)}</span>,
  },
  {
    title: '买入以来',
    dataIndex: 'entry_return',
    width: 88,
    align: 'right',
    render: (v: number | null | undefined) => <span style={{ color: returnColor(v) }}>{fmtSignedPct(v)}</span>,
  },
];

function reasonBlock(overview: StrategyOverview, id: StrategyIdKey) {
  const strategy = overview.strategies[id];
  const state = strategy.state;
  if (state.state === 'cash') {
    return '沪深300 在 MA250 下方：年线限制不执行买入，现金 100%，今日/本段收益记 0。';
  }
  if (state.state === 'defense') {
    const trigger = state.reason?.startsWith('defense_trigger=') || state.reason?.startsWith('defense_node=')
      ? state.reason.split('=')[1]
      : null;
    return `breadth60 低于 30% 且沪深300 在 MA250 下方：${trigger ?? '—'} 收盘触发；防御期 40% 动态权益 + 60% 国债。下一复核节点 ${strategy.action?.next_node ?? '—'}。`;
  }
  if (id === 'gated') return '沪深300 在 MA250 上方：沿用原始策略 top5。';
  if (id === 'defense') return '未同时满足 breadth60<30% 与 MA250 下方：正常沿用原始策略 top5。';
  return '每 5 个交易日一个节点：新买入取前 5，已持有排名 ≤15 继续持有。';
}

/** 单策略详情抽屉：持仓、交易原因、最近事件；防御附加“当前候选篮子”。 */
export default function StrategyDetailDrawer({
  id,
  overview,
  onClose,
}: {
  id: StrategyIdKey | null;
  overview: StrategyOverview;
  onClose: () => void;
}) {
  const events = useStrategyEvents(id ?? 'core');
  const strategy = id ? overview.strategies[id] : null;
  const defenseBasket = useDefenseBasket();
  // overview 只带已缓存的防御预览；缓存冷时由 /defense 自己补，不拖慢总览。
  const preview = overview.defense_preview ?? defenseBasket.data ?? null;
  const screens = Grid.useBreakpoint();

  return (
    <Drawer
      open={id != null}
      onClose={onClose}
      width={screens.md ? 760 : '100%'}
      title={id ? <Space>{LABEL[id]} {stateTag(overview, id)}</Space> : null}
    >
      {id && strategy && (
        <Space direction="vertical" size={16} style={{ width: '100%' }}>
          <Typography.Paragraph style={{ marginBottom: 0 }}>{reasonBlock(overview, id)}</Typography.Paragraph>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            状态生效 {strategy.state.date} · 决策节点 {strategy.state.node_date ?? '—'} · 历史累计{' '}
            {strategy.latest_nav ? fmtPct(strategy.latest_nav.nav - 1, 1) : '—'}（截至 {strategy.nav_as_of ?? '—'}）
          </Typography.Text>
          <Table
            size="small"
            rowKey="code"
            columns={holdingColumns}
            dataSource={strategy.holdings}
            pagination={false}
            scroll={{ x: 760 }}
            locale={{ emptyText: '当前空仓 / 现金' }}
          />
          {id === 'defense' && preview && (
            <Space direction="vertical" size={8} style={{ width: '100%' }}>
              <Typography.Text strong>当前防御候选（若今日触发）</Typography.Text>
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                风险状态 {preview.risk ? '成立' : '不成立'} · breadth60 {fmtPct(preview.breadth60, 1)} · 合格候选{' '}
                {preview.candidate_count} 只。这里展示的是实时计算结果，不是上方历史持仓。
              </Typography.Text>
              <Space size={[6, 6]} wrap>
                {preview.picks.map((p) => (
                  <Tag key={p.code} color="orange">
                    {p.name ? `${p.name}（${p.code}）` : p.code} · {(p.weight * 100).toFixed(1)}%
                  </Tag>
                ))}
                <Tag>
                  {preview.treasury.name}（{preview.treasury.code}） · {(preview.treasury.weight * 100).toFixed(1)}%
                </Tag>
              </Space>
            </Space>
          )}
          {(events.data?.events.length ?? 0) > 0 && (
            <Space direction="vertical" size={8} style={{ width: '100%' }}>
              <Typography.Text strong>最近事件</Typography.Text>
              <Space size={[6, 6]} wrap>
                {[...(events.data?.events ?? [])].slice(-8).reverse().map((event) => (
                  <Tag key={`${event.event_date}-${event.event_type}`} color={event.event_type.includes('trigger') || event.event_type.includes('cash') ? 'orange' : 'blue'}>
                    {event.event_date} {event.event_type}
                  </Tag>
                ))}
              </Space>
            </Space>
          )}
        </Space>
      )}
    </Drawer>
  );
}
