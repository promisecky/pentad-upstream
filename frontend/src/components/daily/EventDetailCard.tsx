import { Alert, Card, Col, Collapse, Descriptions, Row, Space, Table, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useMemo, useState } from 'react';
import type {
  DefenseCandidate,
  StrategyEntityEvent,
  StrategyEntityTrade,
} from '../../api/types';
import { useDefenseBasketAt, useStrategyTrades } from '../../hooks/useDailyPick';
import { fmtNum, fmtPct, fmtSignedPct, returnColor } from '../common/format';
import ExpandedKline from './ExpandedKline';

/** 事件明细只需要代码/名称/权重; 新旧两种持仓类型都能传入。 */
export interface EventHolding {
  code: string;
  name: string | null;
  weight: number;
}

interface HoldingRow extends EventHolding {
  candidate?: DefenseCandidate;
  isTreasury: boolean;
}

function tradeColumns(kind: 'sell' | 'buy', treasuryCode: string): ColumnsType<StrategyEntityTrade> {
  const columns: ColumnsType<StrategyEntityTrade> = [
    { title: '代码', dataIndex: 'code', width: 82 },
    { title: '名称', dataIndex: 'name', render: (v: string | null) => v ?? '—' },
  ];
  if (kind === 'buy') {
    columns.push({
      title: '类型',
      width: 72,
      render: (_, row) => (row.code === treasuryCode ? <Tag>国债</Tag> : <Tag color="red">权益</Tag>),
    });
    columns.push({
      title: '权重',
      dataIndex: 'weight',
      width: 82,
      align: 'right',
      render: (v: number | null) => (v == null ? '—' : fmtPct(v, 1)),
    });
  }
  columns.push({
    title: '价格',
    dataIndex: 'price',
    width: 84,
    align: 'right',
    render: (v: number | null) => fmtNum(v, 3),
  });
  return columns;
}

const candidateColumns: ColumnsType<DefenseCandidate> = [
  { title: '排名', dataIndex: 'rank', width: 68 },
  { title: '代码', dataIndex: 'code', width: 82 },
  { title: '名称', dataIndex: 'name', render: (v: string | null) => v ?? '—' },
  { title: '防御分', dataIndex: 'score', width: 78, align: 'right', render: (v: number) => fmtNum(v, 3) },
  { title: 'Beta', dataIndex: 'beta', width: 70, align: 'right', render: (v: number) => fmtNum(v, 2) },
  { title: '60日波动', dataIndex: 'vol', width: 88, align: 'right', render: (v: number) => fmtPct(v, 1) },
  { title: '成交额', dataIndex: 'amount_yi', width: 88, align: 'right', render: (v: number) => `${fmtNum(v, 1)} 亿` },
  { title: '相关性', dataIndex: 'corr_max', width: 78, align: 'right', render: (v: number) => fmtNum(v, 2) },
  {
    title: '状态',
    dataIndex: 'status',
    width: 150,
    render: (v: string, row) => <Tag color={row.selected ? 'gold' : 'default'}>{v}</Tag>,
  },
];

export default function EventDetailCard({ event, holdings }: { event: StrategyEntityEvent; holdings: EventHolding[] }) {
  const [expanded, setExpanded] = useState<string | null>(null);
  const trades = useStrategyTrades('defense', event.event_date, event.event_date);
  const basket = useDefenseBasketAt(event.event_date);
  const exitDate = event.return_end ?? event.node_date;
  const allTrades = trades.data?.trades ?? [];
  const sells = allTrades.filter((trade) => trade.action === 'sell');
  const buys = allTrades.filter((trade) => trade.action === 'buy');
  const treasuryCode = basket.data?.treasury.code ?? '511010';
  const ranking = useMemo(() => basket.data?.ranking ?? [], [basket.data?.ranking]);
  const rankingByCode = useMemo(() => new Map(ranking.map((row) => [row.code, row])), [ranking]);
  const weightByCode = useMemo(() => new Map(holdings.map((holding) => [holding.code, holding.weight])), [holdings]);
  const treasuryWeight = weightByCode.get(treasuryCode) ?? null;
  const holdingRows = useMemo<HoldingRow[]>(() => {
    const base: EventHolding[] = basket.data
      ? [
          ...basket.data.picks.map((pick) => ({ code: pick.code, name: pick.name, weight: pick.weight })),
          { code: basket.data.treasury.code, name: basket.data.treasury.name, weight: basket.data.treasury.weight },
        ]
      : holdings;
    return base.map((item) => ({
      ...item,
      weight: weightByCode.get(item.code) ?? item.weight,
      candidate: rankingByCode.get(item.code),
      isTreasury: item.code === treasuryCode,
    }));
  }, [basket.data, holdings, rankingByCode, treasuryCode, weightByCode]);

  const holdingColumns: ColumnsType<HoldingRow> = [
    { title: '代码', dataIndex: 'code', width: 82 },
    { title: '名称', dataIndex: 'name', render: (v: string | null) => v ?? '—' },
    {
      title: '主题',
      width: 96,
      render: (_, row) => (row.isTreasury ? <Tag>国债</Tag> : (row.candidate?.theme ?? '—')),
    },
    { title: '权重', dataIndex: 'weight', width: 78, align: 'right', render: (v: number) => fmtPct(v, 1) },
    {
      title: '防御分',
      width: 80,
      align: 'right',
      render: (_, row) => (row.isTreasury ? '—' : fmtNum(row.candidate?.score, 3)),
    },
    {
      title: 'Beta',
      width: 68,
      align: 'right',
      render: (_, row) => (row.isTreasury ? '—' : fmtNum(row.candidate?.beta, 2)),
    },
    {
      title: '60日波动',
      width: 88,
      align: 'right',
      render: (_, row) => (row.isTreasury ? '—' : fmtPct(row.candidate?.vol, 1)),
    },
    {
      title: '下行捕获',
      width: 88,
      align: 'right',
      render: (_, row) => (row.isTreasury ? '—' : fmtNum(row.candidate?.down_capture, 2)),
    },
    {
      title: '成交额',
      width: 88,
      align: 'right',
      render: (_, row) => (row.isTreasury || !row.candidate ? '—' : `${fmtNum(row.candidate.amount_yi, 1)} 亿`),
    },
    {
      title: 'MA60',
      width: 72,
      render: (_, row) => {
        if (row.isTreasury || !row.candidate) return '—';
        return row.candidate.ma60_ok ? <Tag color="green">水上</Tag> : <Tag color="red">水下</Tag>;
      },
    },
    {
      title: '相关性',
      width: 78,
      align: 'right',
      render: (_, row) => (row.isTreasury ? '—' : fmtNum(row.candidate?.corr_max, 2)),
    },
    {
      title: '状态',
      width: 130,
      render: (_, row) =>
        row.isTreasury ? <Tag>现金替代</Tag> : <Tag color={row.candidate?.selected ? 'gold' : 'default'}>{row.candidate?.status ?? '—'}</Tag>,
    },
  ];

  const b = basket.data;
  const breadth = b?.breadth60 ?? event.breadth60 ?? null;
  const threshold = b?.threshold ?? event.breadth_threshold ?? null;
  const belowMa250 = b?.hs300_below_ma250 ?? event.hs300_below_ma250 ?? null;
  const risk = b?.risk ?? event.risk_condition ?? null;
  const candidateCount = b?.candidate_count ?? event.candidate_count ?? null;
  const ma60Above = b?.ma60_above ?? event.ma60_above ?? null;
  const conditions =
    breadth != null && threshold != null && belowMa250 != null
      ? `breadth60 ${fmtPct(breadth, 1)} < ${fmtPct(threshold, 0)} · 沪深300 ${belowMa250 ? '低于' : '高于'} MA250`
      : '收盘确认风险条件后执行';

  return (
    <Card
      size="small"
      title={`周中触发 · ${event.event_date}`}
      extra={
        <Space size={6} wrap>
          <Tag color="orange">非 5 日节点</Tag>
          <Tag>锁定至 {event.node_date ?? '—'}</Tag>
        </Space>
      }
    >
      <Space direction="vertical" size={12} style={{ width: '100%' }}>
        <Descriptions
          size="small"
          bordered
          column={{ xs: 1, sm: 2, lg: 4 }}
          items={[
            { key: 'cond', label: '触发条件', children: conditions },
            {
              key: 'risk',
              label: '风险状态',
              children:
                risk == null ? '—' : <Tag color={risk ? 'red' : 'default'}>{risk ? '触发' : '未触发'}</Tag>,
            },
            {
              key: 'mix',
              label: '防御配置',
              children: b
                ? `${fmtPct(b.equity_weight, 0)} 权益 + ${fmtPct(b.treasury.weight, 0)} 国债`
                : treasuryWeight != null
                  ? `${fmtPct(1 - treasuryWeight, 0)} 权益 + ${fmtPct(treasuryWeight, 0)} 国债`
                  : '40% 权益 + 60% 国债',
            },
            {
              key: 'pool',
              label: '候选池',
              children:
                candidateCount != null
                  ? `${candidateCount} 只候选 · MA60 水上 ${ma60Above ?? '—'} 只`
                  : '—',
            },
          ]}
        />

        <Space size={18} wrap>
          <span>
            防御段收益{' '}
            <b style={{ color: returnColor(event.return) }}>{fmtSignedPct(event.return)}</b>
          </span>
          {event.nav_start != null && event.nav_end != null && (
            <span>
              防御净值 {fmtNum(event.nav_start, 3)} → {fmtNum(event.nav_end, 3)}
            </span>
          )}
          <span>
            沪深300 <b style={{ color: returnColor(event.hs300_return) }}>{fmtSignedPct(event.hs300_return)}</b>
          </span>
          <span>
            前10等权 <b style={{ color: returnColor(event.top10_return) }}>{fmtSignedPct(event.top10_return)}</b>
          </span>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            触发段 {event.event_date} → {exitDate ?? '—'}
          </Typography.Text>
        </Space>

        {basket.error && (
          <Alert
            type="warning"
            showIcon
            message="防御候选明细加载失败"
            description={String(basket.error)}
          />
        )}

        <Row gutter={12}>
          <Col xs={24} lg={12}>
            <Typography.Text type="secondary">卖出进攻策略（{sells.length} 笔）</Typography.Text>
            <Table<StrategyEntityTrade>
              style={{ marginTop: 6 }}
              size="small"
              rowKey={(row) => `${row.trade_date}-${row.code}-${row.action}`}
              columns={tradeColumns('sell', treasuryCode)}
              dataSource={sells}
              loading={trades.isLoading}
              pagination={false}
              scroll={{ x: 420 }}
              locale={{ emptyText: '当日无卖出' }}
            />
          </Col>
          <Col xs={24} lg={12}>
            <Typography.Text type="secondary">买入防御篮子（{buys.length} 笔）</Typography.Text>
            <Table<StrategyEntityTrade>
              style={{ marginTop: 6 }}
              size="small"
              rowKey={(row) => `${row.trade_date}-${row.code}-${row.action}`}
              columns={tradeColumns('buy', treasuryCode)}
              dataSource={buys}
              loading={trades.isLoading}
              pagination={false}
              scroll={{ x: 520 }}
              locale={{ emptyText: '当日无买入' }}
            />
          </Col>
        </Row>

        <Typography.Text type="secondary">防御持仓（触发日收盘买入，权重来自实际账本）</Typography.Text>
        <Table<HoldingRow>
          size="small"
          rowKey="code"
          loading={basket.isLoading}
          columns={holdingColumns}
          dataSource={holdingRows}
          pagination={false}
          scroll={{ x: 1120 }}
          rowClassName={(row) => (row.candidate?.selected || row.isTreasury ? 'daily-row-active' : '')}
          expandable={{
            expandedRowKeys: expanded ? [expanded] : [],
            onExpand: (open, row) => setExpanded(open ? row.code : null),
            expandRowByClick: true,
            expandedRowRender: (row) => (
              <ExpandedKline
                code={row.code}
                nodeDate={event.event_date}
                entryDate={event.event_date}
                exitDate={exitDate ?? undefined}
              />
            ),
          }}
        />

        {ranking.length > 0 && (
          <Collapse
            size="small"
            items={[
              {
                key: 'pool',
                label: `防御候选前 10（入选高亮，共 ${ranking.length} 只）`,
                children: (
                  <Table<DefenseCandidate>
                    size="small"
                    rowKey="code"
                    columns={candidateColumns}
                    dataSource={ranking.slice(0, 10)}
                    pagination={false}
                    scroll={{ x: 820 }}
                    rowClassName={(row) => (row.selected ? 'daily-row-active' : '')}
                  />
                ),
              },
            ]}
          />
        )}
      </Space>
    </Card>
  );
}
