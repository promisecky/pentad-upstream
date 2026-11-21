import { Card, Segmented, Space, Table, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useMemo, useState } from 'react';
import type { StrategyEntityHolding, StrategyEntityNode } from '../../api/types';
import { useStrategyNodes } from '../../hooks/useDailyPick';

type StrategyKey = 'core' | 'gated' | 'defense';

const STRATEGY_OPTIONS = [
  { label: '原始策略', value: 'core' },
  { label: '年线限制', value: 'gated' },
  { label: '防御策略', value: 'defense' },
];

function statusOf(node: StrategyEntityNode): { text: string; color: string } {
  if (node.state?.state === 'cash') return { text: '空仓', color: 'default' };
  if (node.state?.state === 'defense') return { text: '防御中', color: 'red' };
  return { text: '正常', color: 'green' };
}

function HoldingList({ holdings }: { holdings: StrategyEntityHolding[] }) {
  if (holdings.length === 0) return <Typography.Text type="secondary">空仓 / 现金</Typography.Text>;
  return (
    <Space size={[6, 4]} wrap>
      {holdings.map((h) => (
        <Tag key={h.code} color="blue" style={{ marginInlineEnd: 0, whiteSpace: 'normal', lineHeight: 1.6 }}>
          <b>{h.code}</b> {h.name ?? ''} · {(h.weight * 100).toFixed(1)}% · 买入 {h.entry_date ?? '—'}
        </Tag>
      ))}
    </Space>
  );
}

const columns: ColumnsType<StrategyEntityNode> = [
  { title: '节点日期', dataIndex: 'signal_date', width: 112 },
  {
    title: '状态',
    key: 'status',
    width: 92,
    render: (_, node) => {
      const s = statusOf(node);
      return <Tag color={s.color}>{s.text}</Tag>;
    },
  },
  { title: '该节点持仓', key: 'holdings', render: (_, node) => <HoldingList holdings={node.holdings} /> },
];

export default function StrategyHoldingsPanel() {
  const [strategy, setStrategy] = useState<StrategyKey>('core');
  const nodes = useStrategyNodes(strategy);
  const rows = useMemo(
    () => [...(nodes.data?.nodes ?? [])].sort((a, b) => b.signal_date.localeCompare(a.signal_date)),
    [nodes.data],
  );
  return (
    <Card
      size="small"
      title="三策略周度持仓"
      extra={<Segmented size="small" options={STRATEGY_OPTIONS} value={strategy} onChange={(v) => setStrategy(v as StrategyKey)} />}
    >
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        按 5 日换仓节点列出该策略的持仓、权重和首次买入日期；原始、年线、防御三套持仓并不相同。数据来自后端 strategy_holding 实体，当前共 {rows.length} 个节点。
      </Typography.Text>
      <Table<StrategyEntityNode>
        style={{ marginTop: 10 }}
        size="small"
        rowKey="signal_date"
        columns={columns}
        dataSource={rows}
        loading={nodes.isLoading}
        pagination={{ pageSize: 10, showSizeChanger: false, showTotal: (t) => `共 ${t} 个节点` }}
        scroll={{ x: 720 }}
      />
    </Card>
  );
}
