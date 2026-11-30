import { Alert, Card, Col, Row, Space, Statistic, Table, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import type { DefenseBasket, DefenseCandidate, DefensePick } from '../../api/types';
import { useDefenseBasket } from '../../hooks/useDailyPick';

interface RowData extends DefensePick {
  key: string;
  kind: 'equity' | 'treasury';
}

function pct(value: number | null | undefined, digits = 1): string {
  return value == null ? '—' : `${(value * 100).toFixed(digits)}%`;
}

function num(value: number | null | undefined, digits = 2): string {
  return value == null ? '—' : value.toFixed(digits);
}

const columns: ColumnsType<RowData> = [
  { title: '代码', dataIndex: 'code', width: 82 },
  { title: '名称', dataIndex: 'name', width: 190, ellipsis: true, render: (v, r) => `${v ?? r.code}${r.kind === 'treasury' ? ' · 现金底仓' : ''}` },
  { title: '类型', dataIndex: 'theme', width: 90, render: (v, r) => (r.kind === 'treasury' ? '国债' : v) },
  {
    title: 'MA60',
    dataIndex: 'ma60_ok',
    width: 72,
    render: (v, r) =>
      r.kind === 'treasury' ? '—' : v ? <Tag color="green">水上</Tag> : <Tag color="red">水下</Tag>,
  },
  { title: '权重', dataIndex: 'weight', width: 82, align: 'right', render: (v) => pct(v) },
  { title: '防御分', dataIndex: 'score', width: 82, align: 'right', render: (v, r) => (r.kind === 'treasury' ? '—' : num(v, 3)) },
  { title: '下跌捕获', dataIndex: 'down_capture', width: 90, align: 'right', render: (v, r) => (r.kind === 'treasury' ? '—' : num(v, 3)) },
  { title: 'Beta', dataIndex: 'beta', width: 74, align: 'right', render: (v, r) => (r.kind === 'treasury' ? '—' : num(v, 3)) },
  { title: '20日波动', dataIndex: 'vol', width: 92, align: 'right', render: (v, r) => (r.kind === 'treasury' ? '—' : pct(v)) },
  { title: '最大相关', dataIndex: 'corr_max', width: 88, align: 'right', render: (v, r) => (r.kind === 'treasury' ? '—' : num(v, 3)) },
];

const rankingColumns: ColumnsType<DefenseCandidate> = [
  { title: '排名', dataIndex: 'rank', width: 58, align: 'right' },
  { title: '代码', dataIndex: 'code', width: 80 },
  { title: '名称', dataIndex: 'name', width: 180, ellipsis: true, render: (v, r) => v ?? r.code },
  { title: '类型', dataIndex: 'theme', width: 86 },
  {
    title: 'MA60',
    dataIndex: 'ma60_ok',
    width: 72,
    render: (v: boolean) => (v ? <Tag color="green">水上</Tag> : <Tag color="red">水下</Tag>),
  },
  { title: '防御分', dataIndex: 'score', width: 78, align: 'right', render: (v: number) => num(v, 3) },
  { title: '下跌捕获', dataIndex: 'down_capture', width: 86, align: 'right', render: (v: number) => num(v, 2) },
  { title: 'Beta', dataIndex: 'beta', width: 68, align: 'right', render: (v: number) => num(v, 2) },
  { title: '60日波动', dataIndex: 'vol', width: 82, align: 'right', render: (v: number) => pct(v) },
  { title: '最大相关', dataIndex: 'corr_max', width: 84, align: 'right', render: (v: number) => num(v, 2) },
  {
    title: '结果',
    dataIndex: 'status',
    width: 150,
    render: (v: string, r) => (
      <Tag
        color={
          r.selected ? 'green' : v === 'MA60 水下' ? 'red' : v.startsWith('相关性') ? 'orange' : 'default'
        }
      >
        {v}
      </Tag>
    ),
  },
];

export function DefenseStrip() {
  const { data } = useDefenseBasket();
  if (!data) return null;
  return (
    <div
      style={{
        marginBottom: 10,
        padding: '7px 10px',
        borderRadius: 6,
        background: data.risk ? 'var(--pentad-danger-bg)' : 'var(--pentad-success-bg)',
        border: `1px solid ${data.risk ? 'var(--pentad-danger-border)' : 'var(--pentad-success-border)'}`,
      }}
    >
      <Space size={8} wrap>
        <Tag color={data.risk ? 'red' : 'green'} style={{ marginInlineEnd: 0 }}>
          动态防御：{data.risk ? '防御中' : '正常'}
        </Tag>
        <Typography.Text style={{ fontSize: 12 }}>
          breadth60 <b>{pct(data.breadth60)}</b> / 阈值 {pct(data.threshold)}
        </Typography.Text>
        <a href="#defense-basket" style={{ fontSize: 12 }}>
          查看候选防御篮子 ↓
        </a>
      </Space>
    </div>
  );
}

export default function DefensePanel() {
  const { data, isLoading, error } = useDefenseBasket();
  if (error) return <Alert type="error" showIcon message="防御篮子加载失败" description={String(error)} />;
  const d: DefenseBasket | undefined = data;
  const rows: RowData[] = [
    ...(d?.picks ?? []).map((p) => ({ ...p, key: p.code, kind: 'equity' as const })),
    ...(d
      ? [
          {
            key: d.treasury.code,
            code: d.treasury.code,
            name: d.treasury.name,
            theme: '国债',
            weight: d.treasury.weight,
            score: 0,
            corr_max: 0,
            down_capture: 0,
            down_excess: 0,
            beta: 0,
            vol: 0,
            dd120: 0,
            amount_yi: 0,
            kind: 'treasury' as const,
          },
        ]
      : []),
  ];
  return (
    <div id="defense-basket">
    <Card
      size="small"
      loading={isLoading}
      title="动态防御篮子"
    >
      {d && (
        <>
          <Row gutter={16}>
            <Col xs={12} sm={6}>
              <Statistic
                title="风险状态"
                value={d.risk ? '防御中' : '正常'}
                valueStyle={{ color: d.risk ? 'var(--pentad-up)' : 'var(--pentad-down)' }}
              />
            </Col>
            <Col xs={12} sm={6}>
              <Statistic title="breadth60" value={pct(d.breadth60)} suffix={`/ ${pct(d.threshold)}`} />
            </Col>
            <Col xs={12} sm={6}>
              <Statistic
                title="合格候选"
                value={d.candidate_count}
                suffix={`只 · MA60 上方 ${d.ma60_above ?? '—'}`}
              />
            </Col>
            <Col xs={12} sm={6}>
              <Statistic title="数据日" value={d.as_of ?? '—'} />
            </Col>
          </Row>
          <Typography.Text type="secondary" style={{ fontSize: 12, display: 'block', marginTop: 8 }}>
            防御期配置：<b>{pct(d.equity_weight)} 动态权益 + {pct(1 - d.equity_weight)} 国债</b>；触发条件：{'breadth60<30% 且沪深300<MA250'}。这是
            Phase C 回测后的经验比例（回撤优先），不是理论最优；如需调整，修改后端
            <Typography.Text code style={{ fontSize: 11 }}>defense.EQUITY_WEIGHT</Typography.Text>
            后重跑回测与验收。
          </Typography.Text>
          <Typography.Paragraph type="secondary" style={{ fontSize: 12, marginTop: 8, marginBottom: 0 }}>
            <b>计算方式：</b>硬底线（60日下跌捕获 &lt; 1、Beta &lt; 1、20日均额 ≥ 5000万、决策日收盘 ≥ 自身 MA60，排除宽基/QDII/港股/商品/债券）；
            防御分 = z(-下跌捕获) + z(下跌超额) + z(-Beta) + z(-60日波动) + z(120日回撤)；
            按分数从高到低选，MA60 水下跳过，和已选 ETF 的 120 日相关性 &gt; 0.80 跳过；最多 top3，权重 ∝ 1/60日波动，防御期 40% 权益 + 60% 国债。
          </Typography.Paragraph>
          <Alert
            style={{ marginTop: 10 }}
            type={d.risk ? 'warning' : 'info'}
            showIcon
            message={
              d.risk
                ? 'breadth60 已低于 30%，当前处于防御状态；以下为按规则计算的防御篮子。'
                : '当前未触发防御（breadth60 不低于 30%）；以下为“若现在触发”的假设候选。'
            }
          />
          <Table<RowData>
            style={{ marginTop: 12 }}
            size="small"
            rowKey="key"
            columns={columns}
            dataSource={rows}
            pagination={false}
            scroll={{ x: 980 }}
          />
          <Typography.Text type="secondary" style={{ fontSize: 12, display: 'block', marginTop: 10 }}>
            <b>筛选顺序：</b>合格候选 {d.candidate_count} 只 → 按防御分降序 → MA60 水下跳过 → 相关性 &gt; {d.corr_cap} 跳过 → 最多 top3 → inverse-vol 加权。
            下面展示前 40 名，能直接看到谁入选、谁被 MA60 或相关性淘汰。
          </Typography.Text>
          <Table<DefenseCandidate>
            style={{ marginTop: 8 }}
            size="small"
            rowKey="code"
            title={() => '防御候选 TOP 40'}
            columns={rankingColumns}
            dataSource={d.ranking ?? []}
            pagination={false}
            scroll={{ x: 1060 }}
            rowClassName={(r) => (r.selected ? 'daily-row-active' : '')}
          />
          <Typography.Text type="secondary" style={{ fontSize: 12, display: 'block', marginTop: 8 }}>
            进入：{d.entry}；解除：{d.exit}。防御期 {pct(d.equity_weight)} 动态权益 + {pct(1 - d.equity_weight)} 国债；权益按 inverse-vol，相关性上限 {d.corr_cap}。按规则计算，不自动下单。
          </Typography.Text>
        </>
      )}
    </Card>
    </div>
  );
}
