import { Alert, Card, Empty, Space, Table, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import type {
  TodayAllweatherPreview,
  TodayOfficialSection,
  TodayPreviewPosition,
} from '@/api/types/today';
import { fmtNum, fmtPct, fmtSignedPct, fmtSignedPp, returnColor } from '@/shared/format';
import { pnlUnavailable, stateTagColor, stateText } from './allweatherView';

interface HoldingRow {
  code: string;
  name?: string | null;
  weight: number;
  close?: number | null;
  price_date?: string | null;
  stale: boolean;
  dayReturn?: number | null;
  contribution?: number | null;
}

function buildColumns(priceLabel: string): ColumnsType<HoldingRow> {
  return [
    {
      title: '标的',
      width: 210,
      render: (_, row) => (
        <Space size={4} wrap>
          <Typography.Text strong>{row.code}</Typography.Text>
          <Typography.Text ellipsis style={{ maxWidth: 120 }}>
            {row.name || '—'}
          </Typography.Text>
          {row.stale ? <Tag color="orange">陈旧</Tag> : null}
        </Space>
      ),
    },
    {
      title: '权重',
      dataIndex: 'weight',
      width: 88,
      align: 'right',
      render: (value: number) => fmtPct(value, 2),
    },
    {
      title: priceLabel,
      dataIndex: 'close',
      width: 86,
      align: 'right',
      render: (value: number | null | undefined, row) => (
        <Typography.Text type={row.stale ? 'secondary' : undefined}>{fmtNum(value, 3)}</Typography.Text>
      ),
    },
    {
      title: '当日涨跌',
      dataIndex: 'dayReturn',
      width: 100,
      align: 'right',
      render: (value: number | null | undefined, row) => (
        <span style={{ color: row.stale ? undefined : returnColor(value), whiteSpace: 'nowrap' }}>
          {row.stale ? '—' : fmtSignedPct(value, 2)}
        </span>
      ),
    },
    {
      title: '贡献(pp)',
      dataIndex: 'contribution',
      width: 96,
      align: 'right',
      render: (value: number | null | undefined, row) => (
        <span style={{ color: row.stale ? undefined : returnColor(value), whiteSpace: 'nowrap' }}>
          {row.stale ? '—' : fmtSignedPp(value, 2)}
        </span>
      ),
    },
  ];
}

function holdingRows(
  positions: TodayPreviewPosition[] | undefined,
  pnlRows: TodayAllweatherPreview['pnl'],
): HoldingRow[] {
  const pnlByCode = new Map((pnlRows ?? []).map((row) => [row.code, row]));
  return (positions ?? [])
    .map((position: TodayPreviewPosition) => {
      const pnl = pnlByCode.get(position.code);
      return {
        code: position.code,
        name: position.name ?? pnl?.name,
        weight: position.weight,
        close: position.close,
        price_date: position.price_date ?? null,
        stale: Boolean(position.stale || pnl?.stale),
        dayReturn: pnl?.day_return ?? position.day_return ?? null,
        contribution: pnl?.contribution ?? null,
      };
    })
    .sort((a, b) => b.weight - a.weight || a.code.localeCompare(b.code));
}

/**
 * 今日页左卡：始终展示已落库最新交易日的正式持仓。
 * 盘中不随 preview 变化；收益/贡献补全自同一正式日的 PnL 记录。
 */
export default function HoldingsCard({
  section,
  preview,
  loading,
  error,
}: {
  section?: TodayOfficialSection;
  preview?: TodayAllweatherPreview | null;
  loading?: boolean;
  error?: unknown;
}) {
  if (error) {
    return <Alert type="error" showIcon message="当前持仓加载失败" description={String(error)} />;
  }
  const official = section?.data;
  if (!official) {
    return (
      <Card size="small" title="当前持仓" loading={loading}>
        {loading ? null : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无正式持仓" />}
      </Card>
    );
  }

  // 非换仓日的盘中预估跟随最新正式持仓，只更新实时行情与当日盈亏，不改持仓/权重归属。
  const live = preview && !preview.is_rebalance && preview.positions?.length ? preview : null;
  const payload = live ?? official;
  const unavailable = pnlUnavailable(payload.pnl, live?.price_mode ?? null);
  const rows = holdingRows(payload.positions, payload.pnl);
  const positionsCount = live
    ? rows.length
    : (official.positions_count ?? official.positions?.length ?? rows.length);
  const state = live?.state ?? official.state;
  const dataStatus = live ? live.data_status : official.data_status;

  return (
    <Card
      size="small"
      title={
        <Space wrap size={8}>
          <Typography.Text strong>当前持仓</Typography.Text>
          <Tag>持仓截至 {official.date}</Tag>
          {live ? (
            <Tag color="processing">盘中实时 · {live.date ?? '今日'}</Tag>
          ) : (
            <Tag color="green">已落库</Tag>
          )}
        </Space>
      }
      extra={
        <Typography.Text type="secondary">
          {live
            ? `行情 ${live.quote_as_of ?? live.generated_at ?? '—'}`
            : `生成于 ${official.created_at ?? '—'}`}
        </Typography.Text>
      }
    >
      <Space wrap size={16} style={{ marginBottom: 10, fontSize: 12 }}>
        <span>
          状态{' '}
          <Tag color={dataStatus === 'blocked' ? 'red' : stateTagColor(state)}>
            {stateText(state)}
          </Tag>
        </span>
        <span>持仓 {positionsCount} 只</span>
        <span>现金 {fmtPct(payload.cash_weight, 2)}</span>
        <span>净值 {fmtNum(payload.nav, 4)}</span>
        <span>
          当日收益{' '}
          <b style={{ color: unavailable ? undefined : returnColor(payload.day_return) }}>
            {unavailable ? '待行情更新' : fmtSignedPct(payload.day_return)}
          </b>
        </span>
      </Space>
      <Table<HoldingRow>
        rowKey="code"
        size="small"
        pagination={false}
        columns={buildColumns(live ? '现价' : '收盘')}
        dataSource={rows}
        scroll={{ x: 600 }}
        locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="当前空仓（现金 100%）" /> }}
      />
      <Typography.Text type="secondary" style={{ display: 'block', marginTop: 6, fontSize: 12 }}>
        {dataStatus === 'blocked'
          ? '该日正式记录存在数据阻断提示。'
          : live
            ? `持仓来自 ${official.date} 收盘正式记录；现价、当日涨跌与贡献按 ${live.date ?? '今日'} 盘中快照实时更新，不落库。`
            : `当前持仓对标已落库的最新交易日（${official.date}）收盘。`}
      </Typography.Text>
    </Card>
  );
}
