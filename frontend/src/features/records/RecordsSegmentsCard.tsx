import { Card, Empty, Space, Table, Tag, Tooltip, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useMemo } from 'react';
import type { RecordsOverviewRow, RecordsPnlRow } from '@/api/types';
import { fmtNum, fmtPct, fmtSignedPct, fmtSignedPp, returnColor } from '@/shared/format';

const STATE_LABEL: Record<string, string> = { attack: '进攻', defense: '防御', cash: '空仓' };
const REGIME_LABEL: Record<string, string> = { bull: '牛市', bear: '熊市' };

interface SegmentDay {
  row: RecordsOverviewRow;
  segmentReturn: number | null;
  segmentDrawdown: number | null;
}

interface SegmentEtfContribution {
  code: string;
  name: string | null;
  weightStart: number;
  periodReturn: number | null;
  contribution: number;
}

interface SegmentRow {
  key: string;
  startDate: string;
  endDate: string;
  state: string;
  regime: string | null;
  navStart: number;
  navEnd: number;
  segmentReturn: number;
  maxDrawdown: number;
  days: SegmentDay[];
  contributors: SegmentEtfContribution[];
  contributionTotal: number;
  positions: number;
  reason: string | null;
  reasonText: string | null;
  ongoing: boolean;
  brandNew: boolean;
}

interface ContributionItem {
  code: string;
  name: string | null;
  contribution: number;
}

function ContributionList({
  items,
  max = 2,
}: {
  items: ContributionItem[];
  max?: number;
}) {
  if (items.length === 0) return <Typography.Text type="secondary">—</Typography.Text>;
  const visible = items.slice(0, max);
  const tooltip = (
    <div style={{ fontSize: 11, lineHeight: 1.7 }}>
      {items.map((item) => (
        <div key={item.code} style={{ display: 'flex', gap: 12, justifyContent: 'space-between' }}>
          <span>
            {item.name ?? item.code} <span style={{ opacity: 0.6 }}>{item.code}</span>
          </span>
          <span style={{ color: returnColor(item.contribution) }}>{fmtSignedPp(item.contribution)}</span>
        </div>
      ))}
    </div>
  );
  return (
    <Tooltip title={tooltip}>
      <Space direction="vertical" size={0} style={{ fontSize: 11, lineHeight: 1.5, cursor: 'default' }}>
        {visible.map((item) => (
          <span key={item.code}>
            <span style={{ color: 'var(--pentad-muted)' }}>{item.code}</span>{' '}
            <span style={{ color: returnColor(item.contribution) }}>{fmtSignedPp(item.contribution)}</span>
          </span>
        ))}
        {items.length > max && (
          <span style={{ color: 'var(--pentad-muted)' }}>+{items.length - max} 只</span>
        )}
      </Space>
    </Tooltip>
  );
}

/** 每个 ETF 在区间内的真实涨跌与每日贡献累加。 */
function buildEtfContributions(days: SegmentDay[]): SegmentEtfContribution[] {
  const byCode = new Map<
    string,
    {
      code: string;
      name: string | null;
      weightStart: number;
      closeStart: number | null;
      closeEnd: number | null;
      contribution: number;
    }
  >();
  for (const day of days) {
    for (const row of day.row.pnl ?? []) {
      const current = byCode.get(row.code);
      if (current) {
        current.name = current.name ?? row.name;
        current.closeEnd = row.close_end ?? current.closeEnd;
        current.contribution += row.contribution;
      } else {
        byCode.set(row.code, {
          code: row.code,
          name: row.name,
          weightStart: row.weight_start,
          closeStart: row.close_start,
          closeEnd: row.close_end,
          contribution: row.contribution,
        });
      }
    }
  }
  return [...byCode.values()]
    .map((row) => ({
      code: row.code,
      name: row.name,
      weightStart: row.weightStart,
      periodReturn:
        row.closeStart != null && row.closeEnd != null && row.closeStart !== 0
          ? row.closeEnd / row.closeStart - 1
          : null,
      contribution: row.contribution,
    }))
    .sort((left, right) => Math.abs(right.contribution) - Math.abs(left.contribution));
}

function pnlItems(pnl: RecordsPnlRow[] | undefined): ContributionItem[] {
  return [...(pnl ?? [])]
    .sort((left, right) => Math.abs(right.contribution) - Math.abs(left.contribution))
    .map((row) => ({ code: row.code, name: row.name, contribution: row.contribution }));
}

function stateTag(state: string | null | undefined) {
  if (!state) return <Tag>—</Tag>;
  const color = state === 'attack' ? 'red' : state === 'defense' ? 'orange' : 'default';
  return <Tag color={color}>{STATE_LABEL[state] ?? state}</Tag>;
}

function regimeTag(regime: string | null | undefined) {
  if (!regime) return <Tag>—</Tag>;
  return <Tag color={regime === 'bull' ? 'red' : 'green'}>{REGIME_LABEL[regime] ?? regime}</Tag>;
}

function drawdownFromPrices(rows: RecordsOverviewRow[]): number[] {
  let peak: number | null = null;
  return rows.map((row) => {
    peak = peak == null ? row.nav : Math.max(peak, row.nav);
    return row.nav / peak - 1;
  });
}

function buildSegments(rows: RecordsOverviewRow[]): SegmentRow[] {
  const rebalanceIndexes = rows
    .map((row, index) => (row.is_rebalance ? index : -1))
    .filter((index) => index >= 0);
  return rebalanceIndexes
    .map((startIndex, position) => {
      const nextIndex = rebalanceIndexes[position + 1] ?? rows.length - 1;
      const start = rows[startIndex];
      const end = rows[nextIndex];
      const rawDays = rows.slice(startIndex + 1, nextIndex + 1);
      const drawdowns = drawdownFromPrices([start, ...rawDays]);
      const dayRows: SegmentDay[] = rawDays.map((row, index) => ({
        row,
        segmentReturn: start.nav ? row.nav / start.nav - 1 : null,
        segmentDrawdown: drawdowns[index + 1] ?? null,
      }));
      const contributors = buildEtfContributions(dayRows);
      const segmentReturn = start.nav ? end.nav / start.nav - 1 : 0;
      return {
        key: `${start.date}-${end.date}`,
        startDate: start.date,
        endDate: end.date,
        state: start.state,
        regime: start.regime,
        navStart: start.nav,
        navEnd: end.nav,
        segmentReturn,
        maxDrawdown: Math.min(...drawdowns, 0),
        days: dayRows,
        contributors,
        contributionTotal: contributors.reduce((sum, row) => sum + row.contribution, 0),
        positions: end.positions_count ?? start.positions_count,
        reason: start.reason,
        reasonText: start.reason_text,
        ongoing: position === rebalanceIndexes.length - 1,
        brandNew: rawDays.length === 0,
      };
    })
    .reverse();
}

const dayColumns: ColumnsType<SegmentDay> = [
  { title: '日期', width: 108, render: (_, day) => day.row.date },
  { title: '状态', width: 76, render: (_, day) => stateTag(day.row.state) },
  {
    title: '当日收益',
    width: 92,
    align: 'right',
    render: (_, day) => (
      <span style={{ color: returnColor(day.row.day_return) }}>{fmtSignedPct(day.row.day_return)}</span>
    ),
  },
  {
    title: '段内累计',
    width: 92,
    align: 'right',
    render: (_, day) => (
      <span style={{ color: returnColor(day.segmentReturn) }}>{fmtSignedPct(day.segmentReturn)}</span>
    ),
  },
  {
    title: '段内回撤',
    width: 92,
    align: 'right',
    render: (_, day) => (
      <span style={{ color: 'var(--pentad-down)' }}>{fmtSignedPct(day.segmentDrawdown)}</span>
    ),
  },
  { title: '持仓', dataIndex: ['row', 'positions_count'], width: 68, align: 'right' },
  {
    title: '主要贡献',
    width: 146,
    render: (_, day) => <ContributionList items={pnlItems(day.row.pnl)} />,
  },
];

const etfColumns: ColumnsType<SegmentEtfContribution> = [
  { title: '代码', dataIndex: 'code', width: 76 },
  { title: '名称', dataIndex: 'name', width: 180, render: (value: string | null) => value ?? '—' },
  {
    title: '起始权重',
    dataIndex: 'weightStart',
    width: 86,
    align: 'right',
    render: (value: number) => fmtPct(value, 2),
  },
  {
    title: '区间涨跌',
    dataIndex: 'periodReturn',
    width: 90,
    align: 'right',
    render: (value: number | null) => (
      <span style={{ color: returnColor(value) }}>{fmtSignedPct(value)}</span>
    ),
  },
  {
    title: '贡献',
    dataIndex: 'contribution',
    width: 86,
    align: 'right',
    render: (value: number) => (
      <span style={{ color: returnColor(value) }}>{fmtSignedPp(value)}</span>
    ),
  },
];

/** 记录下方的换仓区间聚合；只读 overview 序列，点击展开看日度账本。 */
export default function RecordsSegmentsCard({
  rows,
  onDayClick,
}: {
  rows: RecordsOverviewRow[];
  onDayClick: (date: string) => void;
}) {
  const segments = useMemo(() => buildSegments(rows), [rows]);

  const columns: ColumnsType<SegmentRow> = [
    {
      title: '区间',
      width: 150,
      render: (_, row) => (
        <div>
          <Space size={4} wrap>
            <Typography.Text strong>{row.startDate}</Typography.Text>
            <Typography.Text type="secondary">→</Typography.Text>
            <Typography.Text>{row.endDate}</Typography.Text>
          </Space>
          <div style={{ fontSize: 11, color: 'var(--pentad-muted)' }}>
            {row.brandNew ? '刚建仓' : row.ongoing ? '进行中' : `${row.days.length} 个交易日`}
          </div>
        </div>
      ),
    },
    { title: '状态', width: 76, render: (_, row) => stateTag(row.state) },
    { title: '宏观', width: 76, render: (_, row) => regimeTag(row.regime) },
    {
      title: '净值',
      width: 138,
      align: 'right',
      render: (_, row) => (
        <span style={{ fontSize: 12 }}>
          {fmtNum(row.navStart, 4)} → {fmtNum(row.navEnd, 4)}
        </span>
      ),
    },
    {
      title: '段收益',
      width: 88,
      align: 'right',
      render: (_, row) =>
        row.brandNew ? (
          <Typography.Text type="secondary">—</Typography.Text>
        ) : (
          <span style={{ color: returnColor(row.segmentReturn) }}>{fmtSignedPct(row.segmentReturn)}</span>
        ),
    },
    {
      title: '主要贡献',
      width: 146,
      render: (_, row) => <ContributionList items={row.contributors} />,
    },
    {
      title: '最大回撤',
      width: 90,
      align: 'right',
      render: (_, row) =>
        row.brandNew ? (
          <Typography.Text type="secondary">—</Typography.Text>
        ) : (
          <span style={{ color: 'var(--pentad-down)' }}>{fmtSignedPct(row.maxDrawdown)}</span>
        ),
    },
    { title: '持仓', dataIndex: 'positions', width: 64, align: 'right' },
    {
      title: '换仓原因',
      ellipsis: true,
      render: (_, row) => (
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {row.reasonText ?? row.reason ?? '—'}
        </Typography.Text>
      ),
    },
  ];

  return (
    <Card
      size="small"
      title="换仓区间"
      extra={<Typography.Text type="secondary">每次换仓一段；展开查看日度账本与 ETF 贡献</Typography.Text>}
    >
      <Table<SegmentRow>
        size="small"
        rowKey="key"
        columns={columns}
        dataSource={segments}
        pagination={{ defaultPageSize: 10, showSizeChanger: true, pageSizeOptions: ['10', '20', '50'] }}
        scroll={{ x: 1120 }}
        locale={{ emptyText: '该区间暂无换仓记录' }}
        expandable={{
          expandRowByClick: true,
          expandedRowRender: (segment) => (
            <Space direction="vertical" size={8} style={{ width: '100%' }}>
              <Space wrap size={12} style={{ fontSize: 12 }}>
                <Typography.Link onClick={() => onDayClick(segment.startDate)}>
                  查看建仓日 {segment.startDate}
                </Typography.Link>
                <Typography.Text type="secondary">
                  本段 {segment.brandNew ? '0' : segment.days.length} 个交易日
                </Typography.Text>
                {!segment.brandNew && (
                  <>
                    <Typography.Text type="secondary">
                      段内回撤 {fmtSignedPct(segment.maxDrawdown)}
                    </Typography.Text>
                    <Typography.Text type="secondary">
                      贡献合计 {fmtSignedPp(segment.contributionTotal)}
                    </Typography.Text>
                  </>
                )}
              </Space>
              {segment.days.length === 0 ? (
                <Empty description="本段刚建仓，尚无日度记录" />
              ) : (
                <Table<SegmentDay>
                  size="small"
                  rowKey={(day) => day.row.date}
                  columns={dayColumns}
                  dataSource={segment.days}
                  pagination={false}
                  scroll={{ x: 780 }}
                  onRow={(day) => ({
                    onClick: () => onDayClick(day.row.date),
                    style: { cursor: 'pointer' },
                  })}
                  locale={{ emptyText: '本段暂无日度记录' }}
                />
              )}
              {segment.contributors.length > 0 && (
                <>
                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'baseline',
                      justifyContent: 'space-between',
                      gap: 12,
                      flexWrap: 'wrap',
                    }}
                  >
                    <Typography.Text strong style={{ fontSize: 12 }}>
                      本段 ETF 贡献
                    </Typography.Text>
                    <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                      区间涨跌按首日盘前收盘 → 末日收盘；贡献为每日贡献累加
                    </Typography.Text>
                  </div>
                  <Table<SegmentEtfContribution>
                    size="small"
                    rowKey="code"
                    columns={etfColumns}
                    dataSource={segment.contributors}
                    pagination={false}
                    scroll={{ x: 520 }}
                  />
                </>
              )}
              <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                日度行点击可查看当日持仓、单 ETF 涨跌与贡献；段收益按起点净值到终点净值计算。
              </Typography.Text>
            </Space>
          ),
        }}
      />
    </Card>
  );
}
