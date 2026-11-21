import { Card, Segmented, Space, Table, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useMemo, useState } from 'react';
import strategyHoldings from '../../data/strategyHoldings.json';
import type { StrategyHolding, StrategyHoldings, StrategyNode } from '../../api/types';

type StrategyKey = 'core' | 'gated' | 'defense';

const DATA = strategyHoldings as StrategyHoldings;
const STRATEGY_OPTIONS = [
  { label: '原始策略', value: 'core' },
  { label: '年线限制', value: 'gated' },
  { label: '防御策略', value: 'defense' },
];

function holdingsOf(node: StrategyNode, strategy: StrategyKey): StrategyHolding[] {
  if (strategy === 'gated' && !node.gate) return [];
  return node[strategy];
}

function statusOf(node: StrategyNode, strategy: StrategyKey): { text: string; color: string } {
  if (strategy === 'gated') return node.gate ? { text: '开仓', color: 'green' } : { text: '空仓', color: 'default' };
  if (strategy === 'defense') return node.defense_active ? { text: '防御中', color: 'red' } : { text: '正常', color: 'green' };
  return { text: '正常', color: 'green' };
}

function HoldingList({ holdings }: { holdings: StrategyHolding[] }) {
  if (holdings.length === 0) return <Typography.Text type="secondary">空仓 / 现金</Typography.Text>;
  return (
    <Space size={[6, 4]} wrap>
      {holdings.map((h) => (
        <Tag key={h.code} color="blue" style={{ marginInlineEnd: 0, whiteSpace: 'normal', lineHeight: 1.6 }}>
          <b>{h.code}</b> {h.name ?? ''} · {(h.weight * 100).toFixed(1)}% · 买入 {h.entry_date}
        </Tag>
      ))}
    </Space>
  );
}

interface Row extends StrategyNode {
  key: string;
  strategy: StrategyKey;
}

const columns: ColumnsType<Row> = [
  { title: '节点日期', dataIndex: 'date', width: 112 },
  {
    title: '状态',
    key: 'status',
    width: 92,
    render: (_, r) => {
      const s = statusOf(r, r.strategy);
      return <Tag color={s.color}>{s.text}</Tag>;
    },
  },
  {
    title: '该节点持仓',
    key: 'holdings',
    render: (_, r) => <HoldingList holdings={holdingsOf(r, r.strategy)} />,
  },
];

export default function StrategyHoldingsPanel() {
  const [strategy, setStrategy] = useState<StrategyKey>('core');
  const rows = useMemo<Row[]>(
    () =>
      [...DATA.nodes]
        .filter((n) => n.date <= '2026-11-20')
        .sort((a, b) => b.date.localeCompare(a.date))
        .map((n) => ({ ...n, key: n.date, strategy })),
    [strategy],
  );
  return (
    <Card
      size="small"
      title="三策略周度持仓（研究回测）"
      extra={<Segmented size="small" options={STRATEGY_OPTIONS} value={strategy} onChange={(v) => setStrategy(v as StrategyKey)} />}
    >
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        按 5 日换仓节点列出该策略的持仓、权重和首次买入日期；原始、年线、防御三套持仓并不相同。数据为预计算研究回测（截至 {DATA.nodes[DATA.nodes.length - 1]?.date}），不自动交易。
      </Typography.Text>
      <Table<Row>
        style={{ marginTop: 10 }}
        size="small"
        rowKey="key"
        columns={columns}
        dataSource={rows}
        pagination={{ pageSize: 10, showSizeChanger: false, showTotal: (t) => `共 ${t} 个节点` }}
        scroll={{ x: 720 }}
      />
    </Card>
  );
}
