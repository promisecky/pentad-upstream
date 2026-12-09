import { Alert, Card, Col, Divider, Empty, Grid, Row, Space, Statistic, Tag, Typography } from 'antd';
import { useMemo } from 'react';
import type { DailyLive, DailyRow, StrategyOverview } from '../../api/types';
import { useMacroIntraday } from '../../hooks/useDailyPick';
import ThemedECharts from '../common/ThemedECharts';
import { fmtNum, fmtPct, fmtSignedPct, returnColor } from '../common/format';
import { buildIntradayBreadthOption } from '../macro/macroOptions';
import LiveStatusBar from './LiveStatusBar';
import TodayBreadthProgress from './TodayBreadthProgress';

interface Props {
  overview: StrategyOverview;
  live?: DailyLive;
  quoteAsOf: string | null;
  refreshedAt: string | null;
  refreshing: boolean;
  onRefresh: () => void;
  settled?: DailyRow;
  daysLoading: boolean;
}

function temperatureOf(score: number | null | undefined): { label: string; color: string } {
  if (score == null || !Number.isFinite(score)) return { label: '—', color: 'default' };
  if (score > 0.005) return { label: '偏热', color: 'red' };
  if (score < -0.005) return { label: '偏冷', color: 'green' };
  return { label: '中性', color: 'default' };
}

/**
 * 今日看板：把“收盘决策事实”和“盘中走势”分层，避免同一指标重复展示。
 *
 * - breadth60 收盘是防御状态的事实输入；
 * - breadth60 盘中/上一交易日是实时观察，二者在同一条指标里主次展示；
 * - 沪深300 同理：现价/收盘 + MA250 偏离合在一条；
 * - 涨跌家数只展示一次（盘中用涨跌家数，非盘中用最近结算上涨占比）；
 * - 市场温度只保留“最近结算”的全市场/核心持仓温度，不再重复盘中涨跌。
 */
export default function TodayDashboard({
  overview,
  live,
  quoteAsOf,
  refreshedAt,
  refreshing,
  onRefresh,
  settled,
  daysLoading,
}: Props) {
  const intraday = useMacroIntraday({ adaptive: true });
  const screens = Grid.useBreakpoint();
  const compact = !screens.md;
  const macro = overview.macro;
  const threshold = macro?.breadth_threshold ?? 0.3;
  const risk = Boolean(macro?.risk_condition);
  const below = Boolean(macro?.hs300_below_ma250);
  const gap = macro?.hs300_close != null && macro?.hs300_ma250 ? macro.hs300_close / macro.hs300_ma250 - 1 : null;
  const points = intraday.data?.points;
  const previous = Boolean(intraday.data?.is_previous);
  const hasIntraday = Boolean(points?.length);
  const breadth = hasIntraday ? (intraday.data?.breadth60 ?? null) : (macro?.breadth60 ?? null);
  const breadthLabel = hasIntraday ? (previous ? 'breadth60 · 上一交易日盘中' : 'breadth60 · 盘中估算') : 'breadth60 · 收盘';
  const breadthNote = hasIntraday
    ? `收盘 ${fmtPct(macro?.breadth60, 1)} · 阈值 ${fmtPct(threshold, 1)}`
    : `阈值 ${fmtPct(threshold, 1)}`;
  const hsPrice = hasIntraday ? (intraday.data?.hs300?.price ?? null) : (macro?.hs300_close ?? null);
  const hsLabel = hasIntraday ? (previous ? '沪深300 · 上一交易日现价' : '沪深300 · 现价') : '沪深300 · 收盘';
  const hsNote = hasIntraday
    ? `当日 ${fmtSignedPct(intraday.data?.hs300?.pct ?? null)}`
    : `收盘 ${fmtNum(macro?.hs300_close, 2)}`;
  const widthLabel = hasIntraday
    ? previous
      ? '涨跌家数 · 上一交易日'
      : '涨跌家数 · 盘中'
    : '上涨占比 · 最近结算';
  const widthMain = hasIntraday
    ? `${intraday.data?.up ?? 0} / ${intraday.data?.down ?? 0}`
    : fmtPct(settled?.universe_hit, 1);
  const widthNote = hasIntraday
    ? `平盘 ${intraday.data?.flat ?? 0} · 中位 ${fmtSignedPct(intraday.data?.median_pct ?? null)}`
    : `股票池均值 ${fmtSignedPct(settled?.universe_mean)}`;
  const temperature = temperatureOf(settled?.universe_mean);
  const option = useMemo(
    () => buildIntradayBreadthOption(points ?? [], intraday.data?.threshold ?? threshold, compact),
    [points, intraday.data?.threshold, threshold, compact],
  );
  const chartDate = intraday.data?.trade_date ?? overview.as_of ?? '—';
  const loading = intraday.isLoading || daysLoading;

  return (
    <Card size="small" title="今日看板">
      <LiveStatusBar
        embedded
        overview={overview}
        live={live}
        quoteAsOf={quoteAsOf}
        refreshedAt={refreshedAt}
        refreshing={refreshing}
        onRefresh={onRefresh}
      />

      <Divider style={{ margin: '10px 0' }} />
      <Row gutter={[16, 12]} align="top">
        <Col xs={24} sm={12} md={6}>
          <Statistic
            title={breadthLabel}
            value={breadth == null ? '—' : fmtPct(breadth, 2)}
            valueStyle={{ fontSize: 24, color: breadth != null && breadth < threshold ? 'var(--pentad-up)' : undefined }}
          />
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {breadthNote}
          </Typography.Text>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Statistic
            title={hsLabel}
            value={hsPrice == null ? '—' : fmtNum(hsPrice, 2)}
            valueStyle={{ fontSize: 24 }}
          />
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {hsNote}
          </Typography.Text>
          <Typography.Text type="secondary" style={{ display: 'block', fontSize: 12 }}>
            MA250 {fmtNum(macro?.hs300_ma250, 2)} · 偏离 {fmtSignedPct(gap)} · {below ? '下方' : '上方'}
          </Typography.Text>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Statistic
            title={widthLabel}
            value={widthMain}
            valueStyle={{ fontSize: 24, color: hasIntraday ? undefined : returnColor(settled?.universe_mean) }}
          />
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {widthNote}
          </Typography.Text>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Typography.Text type="secondary" style={{ fontSize: 14 }}>风险状态</Typography.Text>
          <div style={{ marginTop: 6 }}>
            <Tag color={risk ? 'red' : 'green'} style={{ fontSize: 14, padding: '2px 10px' }}>
              {risk ? '防御条件成立' : '防御条件不成立'}
            </Tag>
          </div>
          <Typography.Text type="secondary" style={{ display: 'block', fontSize: 12, marginTop: 6 }}>
            breadth60 &lt; {fmtPct(threshold, 0)} 且沪深300 在 MA250 下方
          </Typography.Text>
        </Col>
      </Row>

      <Divider style={{ margin: '10px 0' }} />
      <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 8, marginBottom: 4 }}>
        <Typography.Text strong>{previous ? '上一交易日盘中走势' : '今日盘中走势'}</Typography.Text>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {chartDate} · {hasIntraday ? `${points?.length ?? 0} 个采样点 · 每 ${intraday.data?.sample_interval_sec ?? 15} 秒` : '等待开盘采样'}
        </Typography.Text>
      </div>
      <TodayBreadthProgress data={intraday.data} updatedAt={intraday.dataUpdatedAt} />
      {intraday.error ? (
        <Alert type="error" showIcon message="今日实时广度加载失败" description={String(intraday.error)} />
      ) : loading ? (
        <Card loading size="small" />
      ) : (points?.length ?? 0) > 1 ? (
        <ThemedECharts option={option} style={{ height: compact ? 200 : 230, overflow: 'hidden' }} notMerge />
      ) : (
        <Empty
          description={
            intraday.data?.sampling_active
              ? `采样点不足，${intraday.data?.sample_interval_sec ?? 15} 秒后自动更新`
              : '非交易时段暂无今日采样'
          }
        />
      )}
      <Typography.Text type="secondary" style={{ display: 'block', fontSize: 12, marginTop: 6 }}>
        {previous
          ? '当前展示上一交易日盘中走势；9:15 后今日开盘采样会自动切换。'
          : '盘中估算：现价高于前 59 个收盘均值，等价于“若今日按现价收盘”的 breadth60；防御触发还需沪深300 < MA250，最终以收盘事实表为准。'}
      </Typography.Text>

      <Divider style={{ margin: '10px 0' }} />
      <Row gutter={[16, 8]} align="middle">
        <Col xs={24} sm={8}>
          <Space size={8} wrap>
            <Typography.Text strong>市场温度</Typography.Text>
            <Tag color={temperature.color}>{temperature.label}</Tag>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {settled ? `最近结算 ${settled.signal_date} → ${settled.next_signal ?? '—'}` : '等待收盘结算'}
            </Typography.Text>
          </Space>
          <Typography.Text type="secondary" style={{ display: 'block', fontSize: 12 }}>
            温度取最近结算日的股票池次日收益；盘中不重复展示涨跌家数。
          </Typography.Text>
        </Col>
        <Col xs={24} sm={8}>
          <Statistic
            title="全市场（最近结算）"
            value={`${fmtSignedPct(settled?.universe_mean)} / ${fmtPct(settled?.universe_hit, 1)}`}
            valueStyle={{ fontSize: 18, color: returnColor(settled?.universe_mean) }}
          />
          <Typography.Text type="secondary" style={{ fontSize: 11 }}>
            均值 / 上涨占比
          </Typography.Text>
        </Col>
        <Col xs={24} sm={8}>
          <Statistic
            title="核心持仓上涨占比"
            value={fmtPct(settled?.core_hit, 1)}
            valueStyle={{ fontSize: 18 }}
          />
          <Typography.Text type="secondary" style={{ fontSize: 11 }}>
            最近结算日核心持仓
          </Typography.Text>
        </Col>
      </Row>
    </Card>
  );
}
