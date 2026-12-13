import { useQueryClient } from '@tanstack/react-query';
import { Alert, Card, Col, DatePicker, Empty, Grid, Row, Segmented, Space, Statistic, Tag, Typography } from 'antd';
import dayjs from 'dayjs';
import type { ECharts } from 'echarts';
import { useEffect, useMemo, useRef, useState } from 'react';
import ThemedECharts from '@/shared/charts/ThemedECharts';
import { fmtSignedPct, returnColor } from '@/shared/format';
import { MACRO_REGIMES, MACRO_REGIME_ORDER } from '@/features/macro/regime';
import RecordDayModal from './RecordDayModal';
import RecordsSegmentsCard from './RecordsSegmentsCard';
import { buildRecordsChartOption } from './recordsChartOption';
import { clearRecordsCache } from './recordsCache';
import { useRecordsOverview } from './useRecords';

type Range = '1y' | '3y' | 'all' | 'custom';

const RANGE_OPTIONS = [
  { label: '近1年', value: '1y' },
  { label: '近3年', value: '3y' },
  { label: '全部', value: 'all' },
];

const STATE_LABEL: Record<string, string> = { attack: '进攻', defense: '防御', cash: '空仓' };

function startForRange(range: Range, customStart: string | null): string | undefined {
  if (range === 'all') return undefined;
  if (range === 'custom') return customStart ?? undefined;
  return dayjs().subtract(range === '1y' ? 1 : 3, 'year').format('YYYY-MM-DD');
}

/** 记录：全天候历史走势 + 换仓区间 + 日度明细。 */
export default function RecordsPage() {
  const screens = Grid.useBreakpoint();
  const isMobile = !screens.md;
  const queryClient = useQueryClient();
  const [range, setRange] = useState<Range>('3y');
  const [customStart, setCustomStart] = useState<string | null>(null);
  const [selectedDate, setSelectedDate] = useState<string | null>(null);

  const start = startForRange(range, customStart);
  const overview = useRecordsOverview(start);
  const data = overview.data;
  const rows = useMemo(() => data?.rows ?? [], [data]);
  const rowsRef = useRef(rows);
  useEffect(() => {
    rowsRef.current = rows;
  }, [rows]);
  const option = useMemo(
    () => (data ? buildRecordsChartOption(data, isMobile) : null),
    [data, isMobile],
  );

  const first = rows[0];
  const last = rows[rows.length - 1];
  const cumulative = first && last && first.nav ? last.nav / first.nav - 1 : null;
  const hs300Cumulative = last?.hs300_nav == null ? null : last.hs300_nav - 1;
  const excess = cumulative == null || hs300Cumulative == null ? null : cumulative - hs300Cumulative;
  const maxDrawdown = rows.length
    ? Math.min(...rows.map((row) => row.drawdown ?? 0))
    : null;
  const selectedRow = selectedDate ? rows.find((row) => row.date === selectedDate) : undefined;

  /** 折线本身很难点中；用 zrender 把任意网格内的点击换算成日期。 */
  const onChartReady = (chart: ECharts) => {
    chart.getZr().on('click', (event) => {
      const point = [event.offsetX, event.offsetY];
      for (const gridIndex of [0, 1, 2]) {
        if (!chart.containPixel({ gridIndex }, point)) continue;
        const converted = chart.convertFromPixel({ gridIndex }, point)?.[0];
        const index = typeof converted === 'number' ? Math.round(converted) : null;
        const date =
          typeof converted === 'string'
            ? converted
            : index == null
              ? undefined
              : rowsRef.current[index]?.date;
        if (date) setSelectedDate(date);
        break;
      }
    });
  };

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      <Card size="small">
        <Typography.Title level={4} style={{ margin: 0 }}>
          全天候记录
        </Typography.Title>
        <Typography.Text type="secondary">
          按日观察净值与回撤；悬停查看 ETF 贡献，点击查看完整归因与成交。
        </Typography.Text>
      </Card>

      <Card
        size="small"
        title="全天候走势"
        extra={
          <div className="records-toolbar">
            <Segmented
              size="small"
              value={range}
              options={RANGE_OPTIONS}
              onChange={(value) => {
                setRange(value as Range);
                setCustomStart(null);
              }}
            />
            <div className="records-toolbar__start">
              <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                启动
              </Typography.Text>
              <DatePicker
                size="small"
                allowClear
                value={customStart ? dayjs(customStart) : start ? dayjs(start) : null}
                placeholder="选择启动日期"
                format="YYYY-MM-DD"
                disabledDate={(current) => Boolean(current && current > dayjs().endOf('day'))}
                onChange={(value) => {
                  if (value) {
                    setCustomStart(value.format('YYYY-MM-DD'));
                    setRange('custom');
                  } else {
                    setCustomStart(null);
                    setRange('3y');
                  }
                }}
              />
              <Typography.Text type="secondary" style={{ fontSize: 11, whiteSpace: 'nowrap' }}>
                截止 {data?.end ?? '最新'}
              </Typography.Text>
              {overview.isFetching && data ? (
                <Typography.Text type="secondary" style={{ fontSize: 11, whiteSpace: 'nowrap' }}>
                  更新中…
                </Typography.Text>
              ) : null}
              <Typography.Link
                className="records-toolbar__refresh"
                style={{ fontSize: 11, whiteSpace: 'nowrap' }}
                title="清除本地记录缓存并重新拉取当前区间，全量重建后可手动刷新"
                onClick={() => {
                  void clearRecordsCache().then(() =>
                    queryClient.invalidateQueries({ queryKey: ['records', 'overview'] }),
                  );
                }}
              >
                刷新历史
              </Typography.Link>
            </div>
          </div>
        }
      >
        {overview.error ? (
          <Alert type="error" showIcon message="记录走势加载失败" description={String(overview.error)} />
        ) : overview.isLoading ? (
          <Card size="small" loading />
        ) : !data || rows.length < 2 ? (
          <Empty description="该区间暂无全天候记录" />
        ) : (
          <Space direction="vertical" size={12} style={{ width: '100%' }}>
            <Row gutter={[16, 12]}>
              <Col xs={12} md={6}>
                <Statistic
                  title="区间累计"
                  value={fmtSignedPct(cumulative)}
                  valueStyle={{ color: returnColor(cumulative) }}
                />
              </Col>
              <Col xs={12} md={6}>
                <Statistic
                  title="最大回撤"
                  value={fmtSignedPct(maxDrawdown)}
                  valueStyle={{ color: returnColor(maxDrawdown) }}
                />
              </Col>
              <Col xs={12} md={6}>
                <Statistic
                  title="相对沪深300"
                  value={fmtSignedPct(excess)}
                  valueStyle={{ color: returnColor(excess) }}
                />
              </Col>
              <Col xs={12} md={6}>
                <Statistic
                  title="当前状态"
                  value={STATE_LABEL[last.state] ?? last.state}
                  valueStyle={{
                    color:
                      last.state === 'defense'
                        ? 'var(--pentad-amber)'
                        : last.state === 'attack'
                          ? 'var(--pentad-up)'
                          : undefined,
                  }}
                  suffix={
                    <Typography.Text type="secondary">
                      {last.regime === 'bear' ? '熊市' : last.regime === 'bull' ? '牛市' : '—'}
                    </Typography.Text>
                  }
                />
              </Col>
            </Row>
            <Space wrap size={8} style={{ fontSize: 12 }}>
              <Typography.Text type="secondary">
                {data.start} → {data.end} · {data.count} 个交易日
              </Typography.Text>
              {MACRO_REGIME_ORDER.map((key) => (
                <Tag key={key} color={MACRO_REGIMES[key].color} style={{ marginInlineEnd: 0 }}>
                  {MACRO_REGIMES[key].label}
                </Tag>
              ))}
              <Typography.Text type="secondary">背景 = 宏观四象限；竖线 = 状态切换</Typography.Text>
            </Space>
            {option ? (
              <ThemedECharts
                option={option}
                style={{ height: screens.md ? 680 : 540 }}
                notMerge
                onChartReady={onChartReady}
              />
            ) : (
              <Empty description="该区间暂无足够的净值数据" />
            )}
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              上格：沪深300 / MA250 偏离与 breadth60；中格：全天候与沪深300累计净值；下格：回撤。
              悬停查看当日 ETF 贡献，点击任意日期查看完整持仓、归因与成交。
            </Typography.Text>
          </Space>
        )}
      </Card>

      {data && rows.length > 0 && (
        <RecordsSegmentsCard rows={rows} onDayClick={setSelectedDate} />
      )}

      <RecordDayModal
        date={selectedDate}
        overviewRow={selectedRow}
        onClose={() => setSelectedDate(null)}
      />
    </Space>
  );
}
