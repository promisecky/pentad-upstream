import { Alert, Card, Col, Empty, Grid, Row, Space, Statistic, Tag, Tooltip, Typography } from 'antd';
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

const BREADTH_COLOR = '#13c2c2';
const UP_RATIO_COLOR = '#1677ff';
const HS300_COLOR = '#722ed1';
const VOL20_COLOR = '#faad14';
const THEME_GROWTH_COLOR = '#eb2f96';

/** 每条百分比曲线按自身波动区间缩放；参考线离数据太远时不撑大坐标轴。 */
function percentRange(
  values: Array<number | null>,
  guide?: number | null,
  clampToPercent = true,
): { min: number; max: number; guideVisible: boolean } {
  const clean = values.filter((value): value is number => value != null && Number.isFinite(value));
  if (!clean.length) return { min: 0, max: 100, guideVisible: false };
  const low = Math.min(...clean);
  const high = Math.max(...clean);
  const span = Math.max(high - low, 2);
  const pad = Math.max(span * 0.15, 0.3);
  const guideVisible =
    guide != null &&
    Number.isFinite(guide) &&
    guide >= low - span * 0.5 &&
    guide <= high + span * 0.5;
  const all = guideVisible && guide != null ? [...clean, guide] : clean;
  const lowAll = Math.min(...all);
  const highAll = Math.max(...all);
  const min = Math.floor(lowAll - pad);
  const max = Math.ceil(highAll + pad);
  return {
    min: clampToPercent ? Math.max(0, min) : min,
    max: clampToPercent ? Math.min(100, max) : max,
    guideVisible,
  };
}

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

  const screens = Grid.useBreakpoint();
  const isMobile = !screens.md;

  const chartOption = useMemo<EChartsOption | null>(() => {
    const points = market?.points ?? [];
    if (points.length < 2) return null;
    const thresholdPct =
      market?.threshold == null ? null : Number((market.threshold * 100).toFixed(2));
    const breadthData = points.map((point) =>
      point.breadth60 == null ? null : Number((point.breadth60 * 100).toFixed(2)),
    );
    const upRatioData = points.map((point) =>
      point.up_ratio_ma10 == null ? null : Number((point.up_ratio_ma10 * 100).toFixed(2)),
    );
    const breadthRange = percentRange(breadthData, thresholdPct);
    const upRatioRange = percentRange(upRatioData, 35);
    const labelSize = isMobile ? 9 : 10;
    return {
      animation: false,
      tooltip: { trigger: 'axis', confine: true },
      legend: {
        top: 0,
        data: ['breadth60', '10日均上涨', '沪深300'],
        itemGap: isMobile ? 6 : 10,
        textStyle: { fontSize: isMobile ? 9 : 10, color: '#8c8c8c' },
      },
      grid: {
        left: isMobile ? 72 : 92,
        right: isMobile ? 50 : 60,
        top: 40,
        bottom: 34,
      },
      xAxis: {
        type: 'category',
        data: points.map((point) => point.time),
        axisLabel: { fontSize: labelSize, color: '#8c8c8c' },
      },
      yAxis: [
        {
          type: 'value',
          min: breadthRange.min,
          max: breadthRange.max,
          splitNumber: 4,
          axisLabel: { formatter: '{value}%', fontSize: labelSize, color: BREADTH_COLOR },
          axisLine: { show: true, lineStyle: { color: BREADTH_COLOR, opacity: 0.35 } },
          axisTick: { show: false },
          splitLine: { lineStyle: { color: '#f0f0f0' } },
        },
        {
          type: 'value',
          position: 'left',
          offset: isMobile ? 36 : 46,
          min: upRatioRange.min,
          max: upRatioRange.max,
          splitNumber: 4,
          axisLabel: { formatter: '{value}%', fontSize: labelSize, color: UP_RATIO_COLOR },
          axisLine: { show: true, lineStyle: { color: UP_RATIO_COLOR, opacity: 0.35 } },
          axisTick: { show: false },
          splitLine: { show: false },
        },
        {
          type: 'value',
          position: 'right',
          name: '沪深300',
          scale: true,
          axisLabel: { fontSize: labelSize, color: HS300_COLOR },
          splitLine: { show: false },
        },
      ],
      dataZoom: [{ type: 'inside' }],
      series: [
        {
          name: 'breadth60',
          type: 'line',
          yAxisIndex: 0,
          showSymbol: false,
          data: breadthData,
          lineStyle: { width: 1.6, color: BREADTH_COLOR },
          itemStyle: { color: BREADTH_COLOR },
          tooltip: {
            valueFormatter: (value: unknown) =>
              value == null || !Number.isFinite(Number(value)) ? '—' : `${Number(value).toFixed(2)}%`,
          },
          markLine:
            thresholdPct == null || !breadthRange.guideVisible
              ? undefined
              : {
                  silent: true,
                  symbol: 'none',
                  lineStyle: { color: BREADTH_COLOR, type: 'dashed', width: 1, opacity: 0.8 },
                  label: {
                    formatter: `阈值 ${thresholdPct.toFixed(0)}%`,
                    position: 'insideEndTop',
                    color: BREADTH_COLOR,
                    fontSize: labelSize,
                  },
                  data: [{ yAxis: thresholdPct }],
                },
        },
        {
          name: '10日均上涨',
          type: 'line',
          yAxisIndex: 1,
          showSymbol: false,
          data: upRatioData,
          lineStyle: { width: 1.6, color: UP_RATIO_COLOR },
          itemStyle: { color: UP_RATIO_COLOR },
          tooltip: {
            valueFormatter: (value: unknown) =>
              value == null || !Number.isFinite(Number(value)) ? '—' : `${Number(value).toFixed(2)}%`,
          },
          markLine: upRatioRange.guideVisible
            ? {
                silent: true,
                symbol: 'none',
                lineStyle: { color: UP_RATIO_COLOR, type: 'dashed', width: 1, opacity: 0.7 },
                label: {
                  formatter: '35%',
                  position: 'insideStartTop',
                  color: UP_RATIO_COLOR,
                  fontSize: labelSize,
                },
                data: [{ yAxis: 35 }],
              }
            : undefined,
        },
        {
          name: '沪深300',
          type: 'line',
          yAxisIndex: 2,
          showSymbol: false,
          data: points.map((point) => point.hs300_price),
          lineStyle: { width: 1.6, color: HS300_COLOR },
          itemStyle: { color: HS300_COLOR },
          tooltip: {
            valueFormatter: (value: unknown) =>
              value == null || !Number.isFinite(Number(value)) ? '—' : Number(value).toFixed(2),
          },
        },
      ],
    };
  }, [isMobile, market]);

  const factorChartOption = useMemo<EChartsOption | null>(() => {
    const points = market?.points ?? [];
    const volData = points.map((point) =>
      point.hs300_vol20 == null ? null : Number((point.hs300_vol20 * 100).toFixed(2)),
    );
    const growthData = points.map((point) =>
      point.theme_share_growth20 == null
        ? null
        : Number((point.theme_share_growth20 * 100).toFixed(2)),
    );
    if (
      points.length < 2 ||
      (!volData.some((value) => value != null) && !growthData.some((value) => value != null))
    ) {
      return null;
    }
    const volRange = percentRange(volData);
    // 主题份额增长20日可为负值，不能按 0~100% 截断，否则负值数据会落到坐标轴之外。
    const growthRange = percentRange(growthData, null, false);
    const labelSize = isMobile ? 9 : 10;
    return {
      animation: false,
      tooltip: { trigger: 'axis', confine: true },
      legend: {
        top: 0,
        data: ['HS300 Vol20', '主题份额增长20日'],
        itemGap: isMobile ? 6 : 10,
        textStyle: { fontSize: isMobile ? 9 : 10, color: '#8c8c8c' },
      },
      grid: {
        left: isMobile ? 72 : 92,
        right: isMobile ? 50 : 60,
        top: 36,
        bottom: 30,
      },
      xAxis: {
        type: 'category',
        data: points.map((point) => point.time),
        axisLabel: { fontSize: labelSize, color: '#8c8c8c' },
      },
      yAxis: [
        {
          type: 'value',
          min: volRange.min,
          max: volRange.max,
          splitNumber: 3,
          axisLabel: { formatter: '{value}%', fontSize: labelSize, color: VOL20_COLOR },
          axisLine: { show: true, lineStyle: { color: VOL20_COLOR, opacity: 0.35 } },
          axisTick: { show: false },
          splitLine: { lineStyle: { color: '#f0f0f0' } },
        },
        {
          type: 'value',
          position: 'right',
          min: growthRange.min,
          max: growthRange.max,
          splitNumber: 3,
          axisLabel: { formatter: '{value}%', fontSize: labelSize, color: THEME_GROWTH_COLOR },
          axisLine: { show: true, lineStyle: { color: THEME_GROWTH_COLOR, opacity: 0.35 } },
          axisTick: { show: false },
          splitLine: { show: false },
        },
      ],
      dataZoom: [{ type: 'inside' }],
      series: [
        {
          name: 'HS300 Vol20',
          type: 'line',
          yAxisIndex: 0,
          showSymbol: false,
          data: volData,
          lineStyle: { width: 1.6, color: VOL20_COLOR },
          itemStyle: { color: VOL20_COLOR },
          tooltip: {
            valueFormatter: (value: unknown) =>
              value == null || !Number.isFinite(Number(value)) ? '—' : `${Number(value).toFixed(2)}%`,
          },
        },
        {
          name: '主题份额增长20日',
          type: 'line',
          yAxisIndex: 1,
          showSymbol: false,
          data: growthData,
          lineStyle: { width: 1.6, color: THEME_GROWTH_COLOR },
          itemStyle: { color: THEME_GROWTH_COLOR },
          tooltip: {
            valueFormatter: (value: unknown) =>
              value == null || !Number.isFinite(Number(value))
                ? '—'
                : `${Number(value) >= 0 ? '+' : ''}${Number(value).toFixed(2)}%`,
          },
        },
      ],
    };
  }, [isMobile, market]);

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
            <Col xs={12} md={3}>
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
            <Col xs={12} md={3}>
              <Statistic
                title="breadth60"
                value={market.breadth60 == null ? '—' : fmtPct(market.breadth60)}
                valueStyle={breadthRisk ? { color: 'var(--pentad-amber)' } : undefined}
              />
            </Col>
            <Col xs={12} md={3}>
              <Statistic
                title={
                  <Tooltip title="当日上涨 ETF 占比的 10 日均值；常态约 50%。高于 35% 才新开防御，已在防御中需 ≤ 30% 或危险解除才退出。">
                    <span>10日均上涨ETF</span>
                  </Tooltip>
                }
                value={market.up_ratio_ma10 == null ? '—' : fmtPct(market.up_ratio_ma10)}
              />
            </Col>
            <Col xs={12} md={3}>
              <Statistic
                title="中位涨跌"
                value={market.median_pct == null ? '—' : fmtSignedPct(market.median_pct)}
                valueStyle={{ color: returnColor(market.median_pct) }}
              />
            </Col>
            <Col xs={12} md={3}>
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
            <Col xs={12} md={3}>
              <Statistic title="有效样本" value={`${market.valid} / ${market.valid + market.missing}`} />
            </Col>
            <Col xs={12} md={3}>
              <Statistic
                title={
                  <Tooltip title="沪深300 20日已实现年化波动率；盘中用实时价估算，收盘后以正式宏观事实为准。">
                    <span>HS300 Vol20</span>
                  </Tooltip>
                }
                value={market.hs300_vol20 == null ? '—' : fmtPct(market.hs300_vol20)}
              />
            </Col>
            <Col xs={12} md={3}>
              <Statistic
                title={
                  <Tooltip title="行业/主题 ETF 20日规模加权总份额增长率（T-1/T-21 份额的原始事实）；策略层再计算过热分位与结构乘数。">
                    <span>主题份额增长20日</span>
                  </Tooltip>
                }
                value={
                  market.theme_share_growth20 == null
                    ? '—'
                    : fmtSignedPct(market.theme_share_growth20)
                }
              />
            </Col>
          </Row>
          <Typography.Paragraph type="secondary" style={{ margin: '10px 0 0', fontSize: 12 }}>
            breadth60 = 权益 ETF 中收盘价高于 MA59 的占比
            {market.threshold == null ? '' : `，当前阈值 ${fmtPct(market.threshold)}`}；
            10日均上涨ETF占比为当日上涨 ETF 占比的 10 日均值，常态约 50%（35% 为恐慌出清参考线）。
            HS300 Vol20 与主题份额增长20日为宏观事实原始值，策略层据此计算暴露路径与结构乘数。
            <br />
            图中两条百分比曲线各自按自身波动区间缩放，轴标签颜色与曲线一致；右轴为沪深300，阈值接近当前区间时以虚线标出。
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
          {factorChartOption && (
            <div style={{ marginTop: 14 }}>
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                宏观事实因子走势
              </Typography.Text>
              <ThemedECharts option={factorChartOption} style={{ height: 180 }} notMerge />
            </div>
          )}
        </>
      )}
    </Card>
  );
}
