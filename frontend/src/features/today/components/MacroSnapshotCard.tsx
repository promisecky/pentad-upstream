import { Alert, Card, Col, Empty, Row, Space, Statistic, Tag, Tooltip, Typography } from 'antd';
import type { EChartsOption } from 'echarts';
import { useMemo } from 'react';
import { Link } from 'react-router-dom';
import type { TodayMacroSection } from '@/api/types/today';
import { DOCS_PATH } from '@/app/routes';
import ThemedECharts from '@/shared/charts/ThemedECharts';
import { fmtPct, fmtSignedPct, returnColor } from '@/shared/format';

const SOURCE_META: Record<string, { text: string; color: string }> = {
  intraday: { text: '盘中快照', color: 'processing' },
  settled: { text: '正式数据', color: 'green' },
  carried: { text: '沿用正式数据', color: 'gold' },
  missing: { text: '缺失', color: 'red' },
};

/** 今日宏观：盘中广度/沪深300 采样，或最近一期正式宏观事实。 */
export default function MacroSnapshotCard({
  section,
  loading,
  error,
}: {
  section?: TodayMacroSection;
  loading?: boolean;
  error?: unknown;
}) {
  const market = section?.data;
  const source = SOURCE_META[section?.source ?? 'missing'] ?? SOURCE_META.missing;
  const sourceText =
    section?.source === 'intraday' && market && !market.is_trading ? '今日快照' : source.text;
  const breadthRisk =
    market?.breadth60 != null &&
    market.threshold != null &&
    market.breadth60 < market.threshold;

  const chartOption = useMemo<EChartsOption | null>(() => {
    const points = market?.points ?? [];
    if (points.length < 2) return null;
    const thresholdPct =
      market?.threshold == null ? null : Number((market.threshold * 100).toFixed(2));
    return {
      animation: false,
      tooltip: { trigger: 'axis', confine: true },
      legend: { top: 0, data: ['breadth60', '10日均上涨', '沪深300'], itemGap: 10 },
      grid: { left: 48, right: 64, top: 36, bottom: 36 },
      xAxis: {
        type: 'category',
        data: points.map((point) => point.time),
        axisLabel: { fontSize: 10, color: '#8c8c8c' },
      },
      yAxis: [
        {
          type: 'value',
          min: 0,
          max: 100,
          interval: 20,
          axisLabel: { formatter: '{value}%', fontSize: 10 },
          splitLine: { lineStyle: { color: '#f0f0f0' } },
        },
        {
          type: 'value',
          name: '沪深300',
          scale: true,
          axisLabel: { fontSize: 10 },
          splitLine: { show: false },
        },
      ],
      dataZoom: [{ type: 'inside' }],
      series: [
        {
          name: 'breadth60',
          type: 'line',
          showSymbol: false,
          data: points.map((point) =>
            point.breadth60 == null ? null : Number((point.breadth60 * 100).toFixed(2)),
          ),
          lineStyle: { width: 1.4, color: '#13c2c2' },
          itemStyle: { color: '#13c2c2' },
          markLine:
            thresholdPct == null
              ? undefined
              : {
                  silent: true,
                  symbol: 'none',
                  lineStyle: { color: '#13c2c2', type: 'dashed', width: 1 },
                  label: {
                    formatter: `阈值 ${thresholdPct.toFixed(0)}%`,
                    position: 'insideEndTop',
                    color: '#13c2c2',
                    fontSize: 10,
                  },
                  data: [{ yAxis: thresholdPct }],
                },
        },
        {
          name: '10日均上涨',
          type: 'line',
          showSymbol: false,
          data: points.map((point) =>
            point.up_ratio_ma10 == null ? null : Number((point.up_ratio_ma10 * 100).toFixed(2)),
          ),
          lineStyle: { width: 1.4, color: '#1677ff' },
          itemStyle: { color: '#1677ff' },
          markLine: {
            silent: true,
            symbol: 'none',
            lineStyle: { color: '#1677ff', type: 'dashed', width: 1, opacity: 0.7 },
            label: {
              formatter: '35%',
              position: 'insideStartTop',
              color: '#1677ff',
              fontSize: 10,
            },
            data: [{ yAxis: 35 }],
          },
        },
        {
          name: '沪深300',
          type: 'line',
          yAxisIndex: 1,
          showSymbol: false,
          data: points.map((point) => point.hs300_price),
          lineStyle: { width: 1.4, color: '#722ed1' },
          itemStyle: { color: '#722ed1' },
        },
      ],
    };
  }, [market]);

  if (error) {
    return <Alert type="error" showIcon message="今日宏观加载失败" description={String(error)} />;
  }
  if (!section || !market) {
    return (
      <Card size="small" title="今日宏观 · 广度与沪深300" loading={loading}>
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无可用的宏观数据" />
      </Card>
    );
  }

  return (
    <Card
      size="small"
      title="今日宏观 · 广度与沪深300"
      extra={
        <Space wrap size={6}>
          <Tag color={source.color}>{sourceText}</Tag>
          <Link
            to={`${DOCS_PATH}/macro-quadrant`}
            style={{ fontSize: 12, color: 'var(--pentad-blue)' }}
          >
            熊牛说明 →
          </Link>
          {breadthRisk && <Tag color="orange">breadth60 低于阈值</Tag>}
          {market.is_previous && <Tag color="default">历史数据日</Tag>}
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            数据日 {market.trade_date} · {section.source === 'intraday' ? '行情' : '生成于'}{' '}
            {market.quote_as_of ?? market.as_of ?? '—'}
          </Typography.Text>
        </Space>
      }
    >
      {section.source === 'missing' ? (
        <Empty description="暂无可用的宏观数据" />
      ) : (
        <>
          <Row gutter={[16, 16]}>
            <Col xs={12} md={4}>
              <Statistic
                title="沪深300"
                value={market.hs300?.price ?? undefined}
                precision={2}
                suffix={
                  market.hs300?.pct == null ? undefined : (
                    <span style={{ color: returnColor(market.hs300.pct), fontSize: 14 }}>
                      {fmtSignedPct(market.hs300.pct)}
                    </span>
                  )
                }
              />
            </Col>
            <Col xs={12} md={4}>
              <Statistic
                title="breadth60"
                value={market.breadth60 == null ? '—' : fmtPct(market.breadth60)}
                valueStyle={breadthRisk ? { color: 'var(--pentad-amber)' } : undefined}
              />
            </Col>
            <Col xs={12} md={4}>
              <Statistic
                title={
                  <Tooltip title="当日上涨 ETF 占比的 10 日均值；常态约 50%。高于 35% 才新开防御，已在防御中需 ≤ 30% 或危险解除才退出。">
                    <span>10日均上涨ETF</span>
                  </Tooltip>
                }
                value={market.up_ratio_ma10 == null ? '—' : fmtPct(market.up_ratio_ma10)}
              />
            </Col>
            <Col xs={12} md={4}>
              <Statistic
                title="中位涨跌"
                value={market.median_pct == null ? '—' : fmtSignedPct(market.median_pct)}
                valueStyle={{ color: returnColor(market.median_pct) }}
              />
            </Col>
            <Col xs={12} md={4}>
              <Statistic
                title="涨 / 跌 / 平"
                value={`${market.up} / ${market.down} / ${market.flat}`}
                formatter={() => (
                  <span>
                    <span style={{ color: 'var(--pentad-up)' }}>{market.up}</span>
                    <span style={{ color: 'var(--pentad-muted)' }}> / </span>
                    <span style={{ color: 'var(--pentad-down)' }}>{market.down}</span>
                    <span style={{ color: 'var(--pentad-muted)' }}> / </span>
                    <span style={{ color: 'var(--pentad-text-secondary)' }}>{market.flat}</span>
                  </span>
                )}
              />
            </Col>
            <Col xs={12} md={4}>
              <Statistic title="有效样本" value={`${market.valid} / ${market.valid + market.missing}`} />
            </Col>
          </Row>
          <Typography.Paragraph type="secondary" style={{ margin: '10px 0 0', fontSize: 12 }}>
            breadth60 = 权益 ETF 中收盘价高于 MA59 的占比
            {market.threshold == null ? '' : `，当前阈值 ${fmtPct(market.threshold)}`}；
            10日均上涨ETF占比为当日上涨 ETF 占比的 10 日均值，常态约 50%。
          </Typography.Paragraph>
          <div style={{ marginTop: 8 }}>
            {chartOption ? (
              <ThemedECharts option={chartOption} style={{ height: 300 }} notMerge />
            ) : (
              <Empty
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description={section.source === 'intraday' ? '盘中采样点不足 2 个，等待下一轮采样' : '该数据日暂无采样点'}
              />
            )}
          </div>
        </>
      )}
    </Card>
  );
}
