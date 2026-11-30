import { Card, Col, Row, Space, Statistic, Table, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import type { StrategyEntityToday } from '../../api/types';
import { useDefenseBasket, useStrategyNav, useStrategyToday } from '../../hooks/useDailyPick';
import type { StrategyKey } from './StrategyNodeDetail';

function pct(v: number | null | undefined): string {
  return v == null ? '—' : `${(v * 100).toFixed(2)}%`;
}

function color(v: number | null | undefined): string | undefined {
  return v == null ? undefined : v >= 0 ? 'var(--pentad-up)' : 'var(--pentad-down)';
}

const columns: ColumnsType<StrategyEntityToday['holdings'][number]> = [
  { title: '代码', dataIndex: 'code', width: 78 },
  { title: '名称', dataIndex: 'name', render: (v: string | null) => v ?? '—' },
  { title: '权重', dataIndex: 'weight', width: 76, align: 'right', render: (v: number) => pct(v) },
  { title: '最新价', dataIndex: 'last_price', width: 82, align: 'right', render: (v: number | null) => (v == null ? '—' : v.toFixed(3)) },
  { title: '今日涨跌', dataIndex: 'day_return', width: 88, align: 'right', render: (v: number | null) => <span style={{ color: color(v) }}>{pct(v)}</span> },
  { title: '节点以来', dataIndex: 'node_return', width: 88, align: 'right', render: (v: number | null) => <span style={{ color: color(v) }}>{pct(v)}</span> },
  { title: '买入日', dataIndex: 'entry_date', width: 102, render: (v: string | null) => v ?? '—' },
];

export default function StrategyTodaySummary({ strategy }: { strategy: StrategyKey }) {
  const today = useStrategyToday(strategy);
  const nav = useStrategyNav(strategy);
  const defense = useDefenseBasket();
  const d: StrategyEntityToday | undefined = today.data;
  if (today.isLoading) return <Card size="small" loading />;
  if (today.error) return <Card size="small"><Typography.Text type="danger">策略状态加载失败：{String(today.error)}</Typography.Text></Card>;
  if (!d) return null;
  const state = d.state.state;
  const isCash = state === 'cash';
  const stateTag =
    isCash ? <Tag color="red">年线下方 · 空仓</Tag> : state === 'defense' ? <Tag color="orange">防御中</Tag> : <Tag color="green">正常</Tag>;
  const trigger = d.state.reason?.startsWith('defense_trigger=') ? d.state.reason.split('=')[1] : null;
  const lastNav = nav.data?.stats?.cumulative;
  return (
    <Card size="small" title={<Space><span>策略状态</span>{stateTag}</Space>}>
      <Row gutter={16}>
        <Col xs={12} sm={6}><Statistic title="数据日" value={d.as_of} /></Col>
        <Col xs={12} sm={6}><Statistic title="今日组合" value={pct(isCash ? 0 : d.day_return)} valueStyle={{ color: color(d.day_return) }} /></Col>
        <Col xs={12} sm={6}><Statistic title="节点以来" value={pct(isCash ? 0 : d.node_return)} valueStyle={{ color: color(d.node_return) }} /></Col>
        <Col xs={12} sm={6}><Statistic title="历史累计" value={lastNav == null ? '—' : pct(lastNav)} valueStyle={{ color: color(lastNav) }} /></Col>
      </Row>
      {trigger && <Typography.Text type="secondary" style={{ display: 'block', marginTop: 8, fontSize: 12 }}>防御触发：{trigger} · 锁到节点 {d.state.node_date ?? '—'}</Typography.Text>}
      {defense.data?.risk && state === 'defense' && (
        <Typography.Text type="secondary" style={{ display: 'block', marginTop: 4, fontSize: 12 }}>
          触发条件：breadth60 {pct(defense.data.breadth60)} &lt; 30% 且沪深300 在 MA250 下方；防御期 40% 权益 + 60% 国债。
        </Typography.Text>
      )}
      <Table
        style={{ marginTop: 12 }}
        size="small"
        rowKey="code"
        columns={columns}
        dataSource={d.holdings}
        pagination={false}
        locale={{ emptyText: '当前空仓 / 现金' }}
        scroll={{ x: 760 }}
      />
      {isCash && <Typography.Text type="secondary" style={{ display: 'block', marginTop: 8 }}>当前不持有 ETF，现金 100%。</Typography.Text>}
    </Card>
  );
}
