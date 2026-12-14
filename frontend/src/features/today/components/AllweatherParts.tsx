import { Alert, Col, Empty, Grid, Row, Space, Statistic, Table, Tag, Tooltip, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import type {
  AllweatherPnlRow,
  AllweatherWarning,
  TodayPreviewPosition,
  TodayPreviewTrade,
} from '@/api/types/today';
import {
  QUANTITY_COLOR,
  fmtNum,
  fmtPct,
  fmtSignedPct,
  fmtSignedPp,
  returnColor,
} from '@/shared/format';
import {
  classifyTrade,
  pnlUnavailable,
  regimeColor,
  regimeText,
  stateColor,
  stateText,
} from './allweatherView';

/** 全天候摘要：状态、宏观、净值、当日收益。 */
export function AllweatherSummary({
  state,
  stateBefore,
  regime,
  nav,
  navStart,
  dayReturn,
  dayReturnTitle = '当日收益',
  unavailable,
}: {
  state?: string | null;
  stateBefore?: string | null;
  regime?: string | null;
  nav?: number | null;
  navStart?: number | null;
  dayReturn?: number | null;
  dayReturnTitle?: string;
  unavailable?: boolean;
}) {
  return (
    <Row gutter={[16, 16]}>
      <Col xs={12} md={6}>
        <Statistic
          title="组合状态"
          value={stateText(state)}
          valueStyle={{ color: stateColor(state) }}
          suffix={
            stateBefore && stateBefore !== state ? (
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                （前 {stateText(stateBefore)}）
              </Typography.Text>
            ) : undefined
          }
        />
      </Col>
      <Col xs={12} md={6}>
        <Statistic title="宏观" value={regimeText(regime)} valueStyle={{ color: regimeColor(regime) }} />
      </Col>
      <Col xs={12} md={6}>
        <Statistic
          title="净值"
          value={nav ?? '—'}
          precision={4}
          suffix={
            navStart && nav ? (
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                （昨 {fmtNum(navStart, 4)}）
              </Typography.Text>
            ) : undefined
          }
        />
      </Col>
      <Col xs={12} md={6}>
        <Statistic
          title={dayReturnTitle}
          value={unavailable ? '待行情更新' : fmtSignedPct(dayReturn)}
          valueStyle={unavailable ? undefined : { color: returnColor(dayReturn) }}
        />
      </Col>
    </Row>
  );
}

export function Warnings({ warnings }: { warnings?: AllweatherWarning[] }) {
  if (!warnings?.length) return null;
  return (
    <Alert
      type="warning"
      showIcon
      style={{ marginTop: 12 }}
      message="数据提示"
      description={
        <Space direction="vertical" size={2}>
          {warnings.map((item) => (
            <span key={item.code}>{item.text}</span>
          ))}
        </Space>
      }
    />
  );
}

export function PnlTable({
  title = '当日收益归因（开盘前持仓）',
  rows,
  contributionSum,
  dayReturn,
  cashWeightStart,
  blocked,
  priceMode,
  subtitle = '含当日收盘计划卖出的标的',
  segmentReturns,
  segmentLabel = '本段涨跌',
  segmentTotal,
  segmentTotalLabel,
  segmentWindow,
}: {
  title?: string;
  rows?: AllweatherPnlRow[];
  contributionSum?: number | null;
  dayReturn?: number | null;
  cashWeightStart?: number | null;
  blocked?: boolean;
  priceMode?: string | null;
  subtitle?: string;
  segmentReturns?: Record<string, number>;
  segmentLabel?: string;
  segmentTotal?: number | null;
  segmentTotalLabel?: string;
  segmentWindow?: string;
}) {
  const screens = Grid.useBreakpoint();
  const isMobile = !screens.md;
  const data = rows ?? [];
  const unavailable = pnlUnavailable(data, priceMode);
  let empty = 'PnL 明细缺失，无法归因';
  if (blocked) empty = '数据阻断，无法计算收益归因';
  else if ((cashWeightStart ?? 0) >= 0.999) empty = '开盘前为空仓（现金 100%），无持仓收益';

  const columns: ColumnsType<AllweatherPnlRow> = [
    { title: '代码', dataIndex: 'code', width: 82 },
    {
      title: '名称',
      dataIndex: 'name',
      width: 160,
      ellipsis: true,
      render: (value: string | null, row) => (
        <Space size={4}>
          <span>{value || '—'}</span>
          {row.stale ? <Tag color="orange">陈旧</Tag> : null}
        </Space>
      ),
    },
    {
      title: '开盘前权重',
      dataIndex: 'weight_start',
      width: 96,
      align: 'right',
      render: (value: number) => fmtPct(value, 2),
    },
    {
      title: 'ETF当日涨跌',
      dataIndex: 'day_return',
      width: 100,
      align: 'right',
      render: (value: number) => (
        <span style={{ color: returnColor(value) }}>{fmtSignedPct(value, 2)}</span>
      ),
    },
    ...(segmentReturns
      ? [
          {
            title: (
              <Tooltip title={`${segmentLabel}：从区间起点到区间终点的涨跌；不是当日收益。`}>
                <span>{segmentLabel}</span>
              </Tooltip>
            ),
            key: 'segment_return',
            width: 92,
            align: 'right',
            render: (_: unknown, row: AllweatherPnlRow) => {
              const value = segmentReturns[row.code];
              return (
                <span style={{ color: returnColor(value) }}>
                  {value == null ? '—' : fmtSignedPct(value)}
                </span>
              );
            },
          } as ColumnsType<AllweatherPnlRow>[number],
        ]
      : []),
    {
      title: (
        <Tooltip title="该 ETF 对组合当日收益的贡献，权重 × 涨跌；所有贡献相加等于组合当日收益。">
          <span>贡献(pp)</span>
        </Tooltip>
      ),
      dataIndex: 'contribution',
      width: 86,
      align: 'right',
      render: (value: number) => (
        <span style={{ color: returnColor(value) }}>{fmtSignedPp(value, 2)}</span>
      ),
    },
  ];

  const mobileColumns: ColumnsType<AllweatherPnlRow> = [
    {
      title: '标的',
      width: 140,
      render: (_, row) => (
        <div style={{ lineHeight: 1.35, minWidth: 0 }}>
          <Space size={4} wrap>
            <Typography.Text strong>{row.code}</Typography.Text>
            <Typography.Text>{row.name || '—'}</Typography.Text>
            {row.stale ? <Tag color="orange">陈旧</Tag> : null}
          </Space>
          {segmentReturns ? (
            <div style={{ fontSize: 11, color: 'var(--pentad-muted)' }}>
              {segmentLabel} {fmtSignedPct(segmentReturns[row.code])}
            </div>
          ) : null}
        </div>
      ),
    },
    {
      title: '权重',
      dataIndex: 'weight_start',
      width: 50,
      align: 'right',
      render: (value: number) => fmtPct(value, 2),
    },
    {
      title: '当日',
      dataIndex: 'day_return',
      width: 54,
      align: 'right',
      render: (value: number) => (
        <span style={{ color: returnColor(value) }}>{fmtSignedPct(value, 2)}</span>
      ),
    },
    {
      title: '贡献',
      dataIndex: 'contribution',
      width: 54,
      align: 'right',
      render: (value: number) => (
        <span style={{ color: returnColor(value) }}>{fmtSignedPp(value, 2)}</span>
      ),
    },
  ];

  return (
    <div>
      <Typography.Text strong>{title}</Typography.Text>
      <Typography.Text type="secondary" style={{ marginLeft: 8, fontSize: 12 }}>
        {subtitle}
      </Typography.Text>
      <Table<AllweatherPnlRow>
        rowKey="code"
        size="small"
        style={{ marginTop: 6 }}
        pagination={false}
        dataSource={data}
        tableLayout={isMobile ? 'fixed' : undefined}
        scroll={isMobile ? undefined : { x: segmentReturns ? 640 : 540 }}
        columns={isMobile ? mobileColumns : columns}
        locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={empty} /> }}
      />
      {data.length > 0 && (
        <Typography.Text type="secondary" style={{ display: 'block', marginTop: 6, fontSize: 12 }}>
          合计贡献 {fmtSignedPp(contributionSum, 2)} · 组合当日收益{' '}
          {unavailable ? '待行情更新' : fmtSignedPct(dayReturn, 2)} · 开盘前现金{' '}
          {fmtPct(cashWeightStart, 2)}（收益按 0 计）
        </Typography.Text>
      )}
      {segmentTotal != null && (
        <Typography.Text style={{ display: 'block', marginTop: 4, fontSize: 12 }}>
          {segmentTotalLabel ?? '区间组合收益'}{' '}
          <b style={{ color: returnColor(segmentTotal) }}>{fmtSignedPct(segmentTotal)}</b>
          {segmentWindow ? (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {' '}· {segmentWindow}
            </Typography.Text>
          ) : null}
        </Typography.Text>
      )}
    </div>
  );
}

export function TradesTable({
  title,
  trades,
  isRebalance,
  blocked,
  cashWeight,
  turnover,
  skipped,
  mode = 'preview',
}: {
  title: string;
  trades?: TodayPreviewTrade[];
  isRebalance?: boolean | null;
  blocked?: boolean;
  cashWeight?: number | null;
  turnover?: number | null;
  skipped?: Array<{ code: string; name?: string | null }>;
  mode?: 'preview' | 'official';
}) {
  const data = trades ?? [];
  if (blocked) {
    return (
      <div>
        <Typography.Text strong>{title}</Typography.Text>
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="数据阻断，未生成操作清单" />
      </div>
    );
  }
  if (!data.length) {
    return (
      <div>
        <Typography.Text strong>{title}</Typography.Text>
        <Alert
          type={isRebalance ? 'info' : 'success'}
          showIcon
          style={{ marginTop: 8 }}
          message={
            isRebalance
              ? '调仓日目标与当前一致，无成交'
              : mode === 'official'
                ? '当日无成交'
                : '今日无需操作，继续持有'
          }
        />
      </div>
    );
  }

  const columns: ColumnsType<TodayPreviewTrade> = [
    {
      title: '动作',
      dataIndex: 'action',
      width: 76,
      render: (_: string, row) => {
        const { label, smallRebalance } = classifyTrade(row);
        const color = smallRebalance ? 'blue' : row.action === 'buy' ? 'red' : 'green';
        return (
          <Tooltip
            title={
              smallRebalance
                ? `调仓前 ${fmtPct(row.prev_weight, 2)} → 目标 ${fmtPct(row.target_weight, 2)}，仅差 ${fmtSignedPp(row.delta_weight, 2)}；这是权重再平衡，不是新增配置。`
                : undefined
            }
          >
            <Tag color={color}>{label}</Tag>
          </Tooltip>
        );
      },
    },
    { title: '代码', dataIndex: 'code', width: 82 },
    { title: '名称', dataIndex: 'name', width: 140, ellipsis: true, render: (v: string | null) => v || '—' },
    {
      title: 'ETF当日涨跌',
      dataIndex: 'day_return',
      width: 100,
      align: 'right',
      render: (value: number | null | undefined) => (
        <span style={{ color: returnColor(value) }}>{value == null ? '—' : fmtSignedPct(value, 2)}</span>
      ),
    },
    {
      title: '调仓前 → 目标',
      key: 'weights',
      width: 170,
      align: 'right',
      render: (_: unknown, row) => (
        <span>
          {fmtPct(row.prev_weight, 2)} → {fmtPct(row.target_weight, 2)}
        </span>
      ),
    },
    {
      title: (
        <Tooltip title="组合权重变动，单位百分点；不是收益率。">
          <span>变动(pp)</span>
        </Tooltip>
      ),
      dataIndex: 'delta_weight',
      width: 92,
      align: 'right',
      render: (value: number) => (
        <span style={{ color: QUANTITY_COLOR }}>{fmtSignedPp(value, 2)}</span>
      ),
    },
    {
      title: '价格',
      dataIndex: 'price',
      width: 82,
      align: 'right',
      render: (value: number | null | undefined, row) => (
        <Tooltip title={row.price_date ? `价格日 ${row.price_date}` : undefined}>
          <span>{value == null ? '—' : fmtNum(value, 3)}</span>
        </Tooltip>
      ),
    },
  ];

  return (
    <div>
      <Typography.Text strong>{title}</Typography.Text>
      <Typography.Text type="secondary" style={{ marginLeft: 8, fontSize: 12 }}>
        {data.length} 笔 · 单边换手 {fmtPct(turnover, 2)} · 操作后现金 {fmtPct(cashWeight, 2)}
      </Typography.Text>
      <Table<TodayPreviewTrade>
        rowKey={(row) => `${row.code}-${row.action}`}
        size="small"
        style={{ marginTop: 6 }}
        pagination={false}
        dataSource={data}
        scroll={{ x: 780 }}
        columns={columns}
      />
      {skipped?.length ? (
        <Alert
          type="warning"
          showIcon
          style={{ marginTop: 8 }}
          message={`目标买入缺当日价格，未生成交易：${skipped
            .map((row) => `${row.code}${row.name ? ` ${row.name}` : ''}`)
            .join('、')}`}
        />
      ) : null}
    </div>
  );
}

export function HoldingsTable({
  title,
  positions,
  cashWeight,
  blocked,
  segmentReturns,
  segmentLabel = '本段涨跌',
  priceLabel = '收盘',
}: {
  title: string;
  positions?: TodayPreviewPosition[];
  cashWeight?: number | null;
  blocked?: boolean;
  segmentReturns?: Record<string, number>;
  segmentLabel?: string;
  priceLabel?: string;
}) {
  const screens = Grid.useBreakpoint();
  const isMobile = !screens.md;
  const data = positions ?? [];
  let empty = '无持仓';
  if (blocked) empty = '持仓不可用（数据阻断）';
  else if ((cashWeight ?? 0) >= 0.999) empty = '空仓（现金 100%）';

  const columns: ColumnsType<TodayPreviewPosition> = [
    { title: '代码', dataIndex: 'code', width: 82 },
    { title: '名称', dataIndex: 'name', width: 160, ellipsis: true, render: (v: string | null) => v || '—' },
    {
      title: '权重',
      dataIndex: 'weight',
      width: 86,
      align: 'right',
      render: (value: number) => fmtPct(value, 2),
    },
    {
      title: (
        <Tooltip title="该 ETF 当日涨跌；盘中预估为今日最新行情，正式记录为记录日收盘涨跌。">
          <span>当日涨跌</span>
        </Tooltip>
      ),
      dataIndex: 'day_return',
      width: 92,
      align: 'right',
      render: (value: number | null | undefined) => (
        <span style={{ color: returnColor(value) }}>
          {value == null ? '—' : fmtSignedPct(value, 2)}
        </span>
      ),
    },
    ...(segmentReturns
      ? [
          {
            title: (
              <Tooltip title={`${segmentLabel}：从区间起点到区间终点的涨跌；不是当日收益。`}>
                <span>{segmentLabel}</span>
              </Tooltip>
            ),
            key: 'segment_return',
            width: 92,
            align: 'right',
            render: (_: unknown, row: TodayPreviewPosition) => {
              const value = segmentReturns[row.code];
              return (
                <span style={{ color: returnColor(value) }}>
                  {value == null ? '—' : fmtSignedPct(value)}
                </span>
              );
            },
          } as ColumnsType<TodayPreviewPosition>[number],
        ]
      : []),
    {
      title: priceLabel,
      dataIndex: 'close',
      width: 86,
      align: 'right',
      render: (value: number | null | undefined) => (value == null ? '—' : fmtNum(value, 3)),
    },
    {
      title: '价格日',
      dataIndex: 'price_date',
      width: 110,
      render: (value: string | null | undefined, row) =>
        value ? (
          <span>
            {value}
            {row.stale ? <Tag color="orange" style={{ marginLeft: 4 }}>陈旧</Tag> : null}
          </span>
        ) : (
          '—'
        ),
    },
  ];

  const mobileColumns: ColumnsType<TodayPreviewPosition> = [
    {
      title: '标的',
      width: 140,
      render: (_, row) => (
        <div style={{ lineHeight: 1.35, minWidth: 0 }}>
          <Space size={4} wrap>
            <Typography.Text strong>{row.code}</Typography.Text>
            <Typography.Text>{row.name || '—'}</Typography.Text>
            {row.stale ? <Tag color="orange">陈旧</Tag> : null}
          </Space>
          {row.price_date ? (
            <div style={{ fontSize: 11, color: 'var(--pentad-muted)' }}>价格日 {row.price_date}</div>
          ) : null}
        </div>
      ),
    },
    {
      title: '权重',
      dataIndex: 'weight',
      width: 50,
      align: 'right',
      render: (value: number) => fmtPct(value, 2),
    },
    {
      title: '当日',
      dataIndex: 'day_return',
      width: 54,
      align: 'right',
      render: (value: number | null | undefined) => (
        <span style={{ color: returnColor(value) }}>
          {value == null ? '—' : fmtSignedPct(value, 2)}
        </span>
      ),
    },
    segmentReturns
      ? {
          title: segmentLabel,
          key: 'segment_return',
          width: 62,
          align: 'right',
          render: (_: unknown, row: TodayPreviewPosition) => {
            const value = segmentReturns[row.code];
            return (
              <span style={{ color: returnColor(value) }}>
                {value == null ? '—' : fmtSignedPct(value)}
              </span>
            );
          },
        }
      : {
          title: priceLabel,
          dataIndex: 'close',
          width: 70,
          align: 'right',
          render: (value: number | null | undefined) => (value == null ? '—' : fmtNum(value, 3)),
        },
  ];

  return (
    <div>
      <Typography.Text strong>{title}</Typography.Text>
      <Table<TodayPreviewPosition>
        rowKey="code"
        size="small"
        style={{ marginTop: 6 }}
        pagination={false}
        dataSource={data}
        tableLayout={isMobile ? 'fixed' : undefined}
        scroll={isMobile ? undefined : { x: segmentReturns ? 752 : 652 }}
        columns={isMobile ? mobileColumns : columns}
        locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={empty} /> }}
      />
      <Typography.Text type="secondary" style={{ display: 'block', marginTop: 6, fontSize: 12 }}>
        现金 {fmtPct(cashWeight, 2)}
      </Typography.Text>
    </div>
  );
}
