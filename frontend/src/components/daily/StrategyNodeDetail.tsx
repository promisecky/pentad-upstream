import { Alert, Card, Space, Table, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import type { DailyNodeDetail, StrategyHolding, StrategyNode } from '../../api/types';
import NodeDetailCard from './NodeDetailCard';

export type StrategyKey = 'core' | 'gated' | 'defense';

interface Props {
  strategy: StrategyKey;
  node: StrategyNode | undefined;
  detail: DailyNodeDetail | undefined;
  loading: boolean;
  error: unknown;
}

function pct(v: number | null | undefined, digits = 1): string {
  return v == null ? '—' : `${(v * 100).toFixed(digits)}%`;
}

function num(v: number | null | undefined, digits = 3): string {
  return v == null ? '—' : v.toFixed(digits);
}

const defenseColumns: ColumnsType<StrategyHolding> = [
  { title: '代码', dataIndex: 'code', width: 80 },
  { title: '名称', dataIndex: 'name', render: (v: string | null) => v ?? '—' },
  {
    title: '权重',
    dataIndex: 'weight',
    width: 82,
    align: 'right',
    render: (v: number) => <b>{pct(v)}</b>,
  },
  {
    title: '防御分',
    dataIndex: 'score',
    width: 80,
    align: 'right',
    render: (v: number | undefined) => (v == null ? '—' : <Tag color="orange">{num(v, 2)}</Tag>),
  },
  { title: '下跌捕获', dataIndex: 'down_capture', width: 86, align: 'right', render: (v: number | undefined) => num(v, 2) },
  { title: 'Beta', dataIndex: 'beta', width: 70, align: 'right', render: (v: number | undefined) => num(v, 2) },
  { title: '60日波动', dataIndex: 'vol', width: 82, align: 'right', render: (v: number | undefined) => pct(v) },
  { title: '120日回撤', dataIndex: 'dd120', width: 92, align: 'right', render: (v: number | undefined) => pct(v) },
  { title: '20日均额', dataIndex: 'amount_yi', width: 92, align: 'right', render: (v: number | undefined) => (v == null ? '—' : `${v} 亿`) },
  { title: '买入日', dataIndex: 'entry_date', width: 100 },
];

function StatusBanner({ strategy, node }: { strategy: StrategyKey; node: StrategyNode | undefined }) {
  if (!node) return <Alert type="warning" showIcon message="该节点没有策略快照，先按原始策略展示。" />;
  if (strategy === 'gated') {
    return node.gate ? (
      <Alert type="success" showIcon message="MA250 上方 · 执行年线策略" description="持仓与原始策略一致。" />
    ) : (
      <Alert type="error" showIcon message="MA250 下方 · 空仓" description="年线限制策略在该节点不持有任何 ETF，现金 100%。" />
    );
  }
  if (strategy === 'defense') {
    return node.defense_active ? (
      <Alert type="warning" showIcon message="MA250 下方 + breadth60 < 30% · 防御" description="切到动态防御篮子：40% 权益 + 60% 国债。" />
    ) : (
      <Alert type="info" showIcon message="正常 · 沿用原始策略" description="未同时满足 MA250 下方和 breadth60<30%，持有原始 top5。" />
    );
  }
  return null;
}

function DefenseFormula({ node }: { node: StrategyNode }) {
  const equity = node.defense.filter((h) => h.code !== '511010');
  return (
    <Space direction="vertical" size={10} style={{ width: '100%' }}>
      <Card size="small" title="防御 ETF 的选择公式">
        <Typography.Paragraph style={{ marginBottom: 8 }}>
          <b>硬底线：</b>60日下跌捕获 &lt; 1 · 60日 Beta &lt; 1 · 20日均额 ≥ 5000 万；排除宽基/QDII/港股/商品/债券。
        </Typography.Paragraph>
        <Typography.Paragraph style={{ marginBottom: 8 }}>
          <b>防御分：</b>z(-下跌捕获) + z(下跌超额) + z(-Beta) + z(-60日波动) + z(120日回撤)，等权求和。
        </Typography.Paragraph>
        <Typography.Paragraph style={{ marginBottom: 8 }}>
          <b>去重：</b>按防御分从高到低选，和已选 ETF 的 120 日收益相关性 &gt; 0.80 就跳过。
        </Typography.Paragraph>
        <Typography.Paragraph style={{ marginBottom: 0 }}>
          <b>权重：</b>最多 top3，权重 ∝ 1/60日波动；防御期总权益 40%，国债 60%。这是回测后的经验配置，不是固定行业名单。
        </Typography.Paragraph>
      </Card>
      <Table<StrategyHolding>
        size="small"
        rowKey="code"
        columns={defenseColumns}
        dataSource={node.defense}
        pagination={false}
        scroll={{ x: 960 }}
      />
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        当前节点动态权益 {equity.length} 只；国债不是选出来的，是防御期的固定风险缓冲。
      </Typography.Text>
    </Space>
  );
}

export default function StrategyNodeDetail({ strategy, node, detail, loading, error }: Props) {
  if (strategy === 'core') {
    return <NodeDetailCard detail={detail} loading={loading} error={error} segmentEnd={node?.return_end} />;
  }
  if (strategy === 'gated' && node && !node.gate) {
    return (
      <Space direction="vertical" size={10} style={{ width: '100%' }}>
        <StatusBanner strategy={strategy} node={node} />
        <Card size="small"><Typography.Text type="secondary">现金 100%，没有买入计划。</Typography.Text></Card>
      </Space>
    );
  }
  if (strategy === 'defense' && node?.defense_active) {
    return (
      <Space direction="vertical" size={10} style={{ width: '100%' }}>
        <StatusBanner strategy={strategy} node={node} />
        <DefenseFormula node={node} />
      </Space>
    );
  }
  return (
    <Space direction="vertical" size={10} style={{ width: '100%' }}>
      <StatusBanner strategy={strategy} node={node} />
      <NodeDetailCard detail={detail} loading={loading} error={error} segmentEnd={node?.return_end} />
    </Space>
  );
}
