import { Alert, Card, Space, Table, Tag, Typography } from 'antd';
import { useState } from 'react';
import type { ColumnsType } from 'antd/es/table';
import type { DailyNodeDetail, DailyNodePick } from '../../api/types';
import { fmtNum, fmtSignedPct, returnColor } from '../common/format';
import { ActionTag } from './actionTag';
import ExpandedKline from './ExpandedKline';
import FactorBreakdown from './FactorBreakdown';
import { codeColumn, nameColumn } from './linkColumns';
import { ruleVersionLabel } from './ruleLabel';

interface Props {
  detail: DailyNodeDetail | undefined;
  loading: boolean;
  error: unknown;
  segmentEnd?: string | null;
}

function rankEndTag(row: DailyNodePick) {
  if (row.rank_status === 'ongoing') return <Typography.Text type="secondary">—</Typography.Text>;
  if (row.rank_status === 'sold') return <Typography.Text type="secondary">已卖出</Typography.Text>;
  if (row.rank_status === 'excluded') return <Tag color="orange">防御剔除</Tag>;
  if (row.rank_end == null) return <Tag>20+</Tag>;
  return <Tag color={row.rank_end <= 5 ? 'gold' : 'blue'}>{row.rank_end}</Tag>;
}

function rankDelta(row: DailyNodePick) {
  if (row.rank_delta == null) return <Typography.Text type="secondary">—</Typography.Text>;
  if (row.rank_delta === 0) return <Typography.Text type="secondary">持平</Typography.Text>;
  const up = row.rank_delta > 0;
  return (
    <span style={{ color: returnColor(row.rank_delta) }}>
      {up ? `↑${row.rank_delta}` : `↓${-row.rank_delta}`}
    </span>
  );
}

function NavSummary({ detail }: { detail: DailyNodeDetail }) {
  const rows = [
    { key: 'core', label: '原始策略', period: detail.nav.core },
    { key: 'gated', label: '年线限制', period: detail.nav.gated },
    { key: 'defense', label: '策略+防御', period: detail.nav.defense },
    { key: 'hs300', label: '沪深300', period: detail.nav.hs300 },
    {
      key: 'top10',
      label: '前10等权',
      period: {
        start: null,
        end: null,
        start_date: null,
        end_date: null,
        return: detail.nav.top10_return,
      },
    },
  ];
  return (
    <Space direction="vertical" size={4} style={{ width: '100%' }}>
      <Typography.Text type="secondary">
        净值 {detail.nav.start_date} → {detail.nav.end_date ?? '最新'}（账本净值，起点为节点日收盘）
      </Typography.Text>
      <Table
        size="small"
        rowKey="key"
        pagination={false}
        dataSource={rows}
        tableLayout="fixed"
        scroll={{ x: 520 }}
        columns={[
          { title: '口径', dataIndex: 'label', width: 100 },
          { title: '起点净值', width: 110, align: 'right', render: (_, row) => fmtNum(row.period.start, 3) },
          { title: '终点净值', width: 110, align: 'right', render: (_, row) => fmtNum(row.period.end, 3) },
          {
            title: '区间收益',
            width: 100,
            align: 'right',
            render: (_, row) => (
              <span style={{ color: returnColor(row.period.return) }}>{fmtSignedPct(row.period.return)}</span>
            ),
          },
        ]}
      />
    </Space>
  );
}

const holdingColumns: ColumnsType<DailyNodePick> = [
  codeColumn<DailyNodePick>(86),
  nameColumn<DailyNodePick>(),
  { title: '主题', dataIndex: 'theme', width: 96, render: (v: string | null) => v ?? '—' },
  {
    title: '节点排名',
    width: 88,
    render: (_, row) => <Tag color={row.core_rank <= 5 ? 'gold' : 'blue'}>{row.core_rank}</Tag>,
  },
  { title: '期末排名', width: 96, render: (_, row) => rankEndTag(row) },
  { title: '变化', width: 82, render: (_, row) => rankDelta(row) },
  { title: '策略分', width: 90, align: 'right', render: (_, row) => fmtNum(row.core_score) },
  {
    title: '买入',
    width: 118,
    align: 'right',
    render: (_, row) => (
      <div>
        <div>{fmtNum(row.entry_price ?? row.price, 3)}</div>
        <div style={{ fontSize: 11, color: 'var(--pentad-muted)' }}>{row.entry_date ?? '—'}</div>
      </div>
    ),
  },
  {
    title: '卖出',
    width: 118,
    align: 'right',
    render: (_, row) => (
      <div>
        <div>{fmtNum(row.next_price, 3)}</div>
        <div style={{ fontSize: 11, color: 'var(--pentad-muted)' }}>{row.exit_date ?? '持有中'}</div>
      </div>
    ),
  },
  {
    title: '区间收益',
    width: 100,
    align: 'right',
    render: (_, row) => (
      <div>
        <div style={{ color: returnColor(row.return) }}>{fmtSignedPct(row.return)}</div>
        {row.mark_date && <div style={{ fontSize: 10, color: 'var(--pentad-muted)' }}>至 {row.mark_date}</div>}
      </div>
    ),
  },
  { title: '动作', width: 104, render: (_, row) => <ActionTag action={row.action} /> },
];

function rankedColumns(signalDate: string): ColumnsType<DailyNodePick> {
  return [
    codeColumn<DailyNodePick>(90),
    nameColumn<DailyNodePick>(),
    { title: '主题', dataIndex: 'theme', width: 100, render: (v: string | null) => v ?? '—' },
    {
      title: '节点排名',
      width: 88,
      render: (_, row) => <Tag color={row.core_rank <= 5 ? 'gold' : 'default'}>{row.core_rank}</Tag>,
    },
    { title: '期末排名', width: 96, render: (_, row) => rankEndTag(row) },
    { title: '变化', width: 82, render: (_, row) => rankDelta(row) },
    { title: '策略分', width: 92, align: 'right', render: (_, row) => fmtNum(row.core_score) },
    {
      title: '节点收盘',
      width: 112,
      align: 'right',
      render: (_, row) => (
        <div>
          <div>{fmtNum(row.price, 3)}</div>
          <div style={{ fontSize: 11, color: 'var(--pentad-muted)' }}>{signalDate}</div>
        </div>
      ),
    },
    {
      title: '期末收盘',
      width: 112,
      align: 'right',
      render: (_, row) => (
        <div>
          <div>{fmtNum(row.end_price, 3)}</div>
          <div style={{ fontSize: 11, color: 'var(--pentad-muted)' }}>{row.end_date ?? '—'}</div>
        </div>
      ),
    },
    {
      title: '区间收益',
      width: 100,
      align: 'right',
      render: (_, row) => (
        <span style={{ color: returnColor(row.period_return) }}>{fmtSignedPct(row.period_return)}</span>
      ),
    },
    { title: '动作', width: 104, render: (_, row) => (row.action === 'rank' ? '—' : <ActionTag action={row.action} />) },
  ];
}

export default function NodeDetailCard({ detail, loading, error, segmentEnd }: Props) {
  // 同一时间只展开一个标的; 行点击与行首箭头共用这一份状态。
  const [expanded, setExpanded] = useState<string | null>(null);
  const [rankedExpanded, setRankedExpanded] = useState<string | null>(null);
  if (error) {
    return <Alert type="error" showIcon message="节点明细加载失败" description={String(error)} />;
  }
  if (loading) return <Card size="small" loading />;
  if (!detail) return null;

  const held = new Set(detail.holdings.map((p) => p.code));

  return (
    <Card
      size="small"
      title={detail.override ? `周中防御强换 ${detail.signal_date}` : `换仓节点 ${detail.signal_date}`}
      extra={
        <Space size={8} wrap>
          {detail.override && <Tag color="volcano">周中强换</Tag>}
          <Tag color="blue">{ruleVersionLabel(detail.rule_version)}</Tag>
          <Tag>{detail.next_rebalance ? `下次换仓 ${detail.next_rebalance}` : '已到日历尾部'}</Tag>
          <Typography.Text type="secondary">
            {detail.scored != null && `评分池 ${detail.scored} · `}
            {detail.override ? '强换后等权收益' : '节点等权收益'}{' '}
            <span style={{ color: returnColor(detail.return) }}>{fmtSignedPct(detail.return)}</span>
            {detail.ongoing && `（本段至今，截至 ${detail.as_of ?? '最新'}）`}
          </Typography.Text>
        </Space>
      }
    >
      <Space direction="vertical" size={12} style={{ width: '100%' }}>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {detail.override
            ? '周中防御触发：核心在当日收盘卖出防御候选池内的重叠持仓，并按排名补齐目标；下一节点恢复常规换仓。持仓按决策日收盘价计价，等权、不扣费用。'
            : '每 5 个交易日换仓一次：策略分和目标都只用 T-1 份额，节点日收盘同时卖出掉出前 15 的持仓、买入新的前 5 名。持仓按节点收盘价计价，等权、不扣费用，与日度归因同口径。'}
          上方列表点任意一行看该节点明细；下方持仓点任意行或行首箭头展开该标的 K 线（红色=买入日、
          蓝色=卖出日、灰色虚线=节点日）、持有期逐日涨跌与策略分构成。
        </Typography.Text>

        <NavSummary detail={detail} />

        <Table<DailyNodePick>
          size="small"
          rowKey="code"
          columns={holdingColumns}
          dataSource={detail.holdings}
          pagination={false}
          scroll={{ x: 1220 }}
          rowClassName={(row) => (row.code === expanded ? 'daily-row-active' : '')}
          onRow={(row) => ({
            onClick: () => setExpanded((cur) => (cur === row.code ? null : row.code)),
            style: { cursor: 'pointer' },
          })}
          expandable={{
            expandedRowKeys: expanded ? [expanded] : [],
            onExpand: (isOpen, row) => setExpanded(isOpen ? row.code : null),
            expandedRowRender: (row) => (
              <Space direction="vertical" size={12} style={{ width: '100%' }}>
                <ExpandedKline
                  code={row.code}
                  nodeDate={detail.signal_date}
                  entryDate={row.entry_date}
                  exitDate={segmentEnd ?? row.exit_date}
                />
                <FactorBreakdown
                  factors={row.factors}
                  total={row.core_score}
                  date={detail.signal_date}
                  scored={detail.scored}
                />
              </Space>
            ),
          }}
        />

        {detail.sells.length > 0 && (
          <Space size={6} wrap>
            <Typography.Text type="secondary">本次卖出：</Typography.Text>
            {detail.sells.map((p) => (
              <Tag key={p.code}>
                {p.name ? `${p.name}（${p.code}）` : p.code} · 排名 {p.rank_start ?? '不在评分池'} · 决策日收盘卖 · {fmtSignedPct(p.return)}
              </Tag>
            ))}
          </Space>
        )}

        <Typography.Text type="secondary">策略评分前 20</Typography.Text>
        <Table<DailyNodePick>
          size="small"
          rowKey="code"
          columns={rankedColumns(detail.signal_date)}
          dataSource={detail.ranked}
          pagination={{ defaultPageSize: 5, pageSizeOptions: [5, 10, 20], showSizeChanger: true, size: 'small' }}
          scroll={{ x: 1120 }}
          rowClassName={(row) => (row.code === rankedExpanded ? 'daily-row-active' : '')}
          onRow={(row) => ({
            onClick: () => setRankedExpanded((cur) => (cur === row.code ? null : row.code)),
            style: { cursor: 'pointer', background: held.has(row.code) ? 'var(--pentad-held-bg)' : undefined },
          })}
          expandable={{
            expandedRowKeys: rankedExpanded ? [rankedExpanded] : [],
            onExpand: (isOpen, row) => setRankedExpanded(isOpen ? row.code : null),
            expandedRowRender: (row) => (
              <Space direction="vertical" size={12} style={{ width: '100%' }}>
                <ExpandedKline
                  code={row.code}
                  nodeDate={detail.signal_date}
                  entryDate={row.action === 'rank' ? null : row.entry_date}
                  exitDate={row.action === 'rank' ? null : (segmentEnd ?? row.exit_date)}
                />
                <FactorBreakdown
                  factors={row.factors}
                  total={row.core_score}
                  date={detail.signal_date}
                  scored={detail.scored}
                />
              </Space>
            ),
          }}
        />
      </Space>
    </Card>
  );
}
