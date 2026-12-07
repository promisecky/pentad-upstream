import { Alert, Card, Col, Empty, Progress, Row, Space, Statistic, Tag, Typography } from 'antd';
import { useMemo } from 'react';
import { useMacroIntraday } from '../../hooks/useDailyPick';
import ThemedECharts from '../common/ThemedECharts';
import { fmtNum, fmtPct, fmtSignedPct, returnColor } from '../common/format';
import { buildIntradayBreadthOption } from '../macro/macroOptions';

/** 今日盘中广度：交易时段每 60 秒采样，非交易时段保留最近一次采样。 */
export default function IntradayBreadthCard() {
  const intraday = useMacroIntraday();
  const live = intraday.data;
  const previous = Boolean(live?.is_previous);
  const option = useMemo(
    () => buildIntradayBreadthOption(live?.points ?? [], live?.threshold ?? 0.3),
    [live?.points, live?.threshold],
  );

  return (
    <Card
      size="small"
      title={
        <Space size={8} wrap>
          <span>今日市场广度</span>
          <Tag color={previous ? 'gold' : live?.live ? 'red' : live?.points.length ? 'default' : 'blue'}>
            {previous ? '上一交易日' : live?.live ? '盘中采样' : live?.points.length ? '非交易时段' : '等待采样'}
          </Tag>
        </Space>
      }
      extra={
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {previous ? `${live?.trade_date} · ` : ''}
          {live?.quote_as_of ? `现价 ${live.quote_as_of}` : '每 60 秒采样'} · 阈值：
          {live?.as_of ?? '上一收盘'} 前 59 个收盘均值
        </Typography.Text>
      }
    >
      {intraday.isLoading ? (
        <Card loading size="small" />
      ) : intraday.error ? (
        <Alert type="error" showIcon message="今日实时广度加载失败" description={String(intraday.error)} />
      ) : live && live.points.length > 0 ? (
        <>
          <Row gutter={[16, 12]}>
            <Col xs={12} md={6}>
              <Statistic
                title="breadth60（盘中估算）"
                value={live.breadth60 == null ? '—' : fmtPct(live.breadth60, 2)}
                valueStyle={{
                  fontSize: 22,
                  color: live.breadth60 != null && live.breadth60 < live.threshold ? 'var(--pentad-up)' : undefined,
                }}
              />
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                水上 {live.above} · 水下 {live.below} · 覆盖 {live.valid}
                {live.missing > 0 ? ` · 缺价 ${live.missing}` : ''}
              </Typography.Text>
            </Col>
            <Col xs={12} md={6}>
              <Statistic title="上涨 / 下跌" value={`${live.up} / ${live.down}`} valueStyle={{ fontSize: 22 }} />
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                平盘 {live.flat} · 中位涨跌{' '}
                <span style={{ color: returnColor(live.median_pct) }}>{fmtSignedPct(live.median_pct)}</span>
              </Typography.Text>
            </Col>
            <Col xs={12} md={6}>
              <Statistic
                title="沪深300（现价）"
                value={live.hs300?.price == null ? '—' : fmtNum(live.hs300?.price ?? null, 2)}
                valueStyle={{ fontSize: 22 }}
              />
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                当日{' '}
                <span style={{ color: returnColor(live.hs300?.pct ?? null) }}>
                  {fmtSignedPct(live.hs300?.pct ?? null)}
                </span>
              </Typography.Text>
            </Col>
            <Col xs={12} md={6}>
              <Statistic title="采样点数" value={live.points.length} valueStyle={{ fontSize: 22 }} />
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                每 60 秒一个点，仅交易时段
              </Typography.Text>
            </Col>
          </Row>
          <Progress
            percent={Math.max(0, Math.min(100, (live.breadth60 ?? 0) * 100))}
            showInfo={false}
            strokeColor={live.breadth60 != null && live.breadth60 < live.threshold ? 'var(--pentad-up)' : 'var(--pentad-cyan)'}
            trailColor="var(--pentad-border)"
            style={{ marginTop: 12 }}
          />
          {live.points.length > 1 ? (
            <ThemedECharts option={option} style={{ height: 220, overflow: 'hidden' }} notMerge />
          ) : (
            <Empty description={live.is_trading ? '采样点不足，60 秒后自动更新' : '非交易时段暂无今日采样'} />
          )}
          <Typography.Text type="secondary" style={{ fontSize: 12, display: 'block', marginTop: 6 }}>
            {previous
              ? '当前展示上一交易日盘中走势；9:15 后今日开盘采样会自动切换。'
              : '盘中估算：现价高于前 59 个收盘均值，等价于“若今日按现价收盘”的 breadth60；防御触发还需沪深300 < MA250，最终以收盘事实表为准。'}
          </Typography.Text>
        </>
      ) : (
        <Alert
          type="info"
          showIcon
          message="非交易时段，等待采样"
          description="今日盘中广度尚无采样点；上方宏观数据仍为上一收盘。交易时段每 60 秒更新，防御触发以收盘事实表为准。"
        />
      )}
    </Card>
  );
}
