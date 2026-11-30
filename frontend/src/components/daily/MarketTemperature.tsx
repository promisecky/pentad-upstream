import { Card, Col, Row, Space, Statistic, Tag, Typography } from 'antd';
import { useMemo } from 'react';
import type { DailyRow, DailyScreenRow, MacroLiveSummary } from '../../api/types';
import { fmtPct, fmtSignedPct, returnColor } from '../common/format';

function percentile(values: number[], q: number): number | null {
  if (values.length === 0) return null;
  const pos = (values.length - 1) * q;
  const lo = Math.floor(pos);
  const hi = Math.ceil(pos);
  if (lo === hi) return values[lo];
  return values[lo] + (values[hi] - values[lo]) * (pos - lo);
}

interface LiveStats {
  n: number;
  up: number;
  down: number;
  flat: number;
  median: number;
  mean: number;
  top: Array<{ code: string; name: string | null; pct: number }>;
  bottom: Array<{ code: string; name: string | null; pct: number }>;
}

/** 市场温度：实时用全量排名行算涨跌家数/中位数；非实时用最近结算日的股票池均值/上涨占比。 */
function EmptyTemperature({ message }: { message: string }) {
  return (
    <Space direction="vertical" size={8} style={{ width: '100%' }}>
      <Row gutter={8}>
        {['上涨', '下跌', '平盘', '中位数'].map((title) => (
          <Col span={6} key={title}>
            <Statistic title={title} value="—" valueStyle={{ fontSize: 20, color: 'var(--pentad-faint)' }} />
          </Col>
        ))}
      </Row>
      <div style={{ height: 10, borderRadius: 5, background: 'var(--pentad-border)' }} />
      <Typography.Text type="secondary" style={{ fontSize: 11 }}>
        {message}
      </Typography.Text>
    </Space>
  );
}

export default function MarketTemperature({
  rows,
  point,
  settled,
  live,
  loading,
}: {
  rows?: DailyScreenRow[];
  /** 轻量盘中汇总缓存：优先于 rows 使用，避免等 3MB 全量排名。 */
  point?: MacroLiveSummary | null;
  settled?: DailyRow;
  live: boolean;
  loading?: boolean;
}) {
  const stats = useMemo<LiveStats | null>(() => {
    if (point && point.up + point.down + point.flat > 0) {
      const n = point.up + point.down + point.flat;
      return {
        n,
        up: point.up,
        down: point.down,
        flat: point.flat,
        median: point.median_pct ?? 0,
        mean: 0,
        top: [],
        bottom: [],
      };
    }
    const values = (rows ?? [])
      .filter((row) => row.fund_type === '指数型-股票' && row.quote?.pct != null)
      .map((row) => ({ code: row.code, name: row.name, pct: row.quote!.pct! }));
    if (values.length === 0) return null;
    const sorted = [...values].sort((a, b) => a.pct - b.pct);
    const up = values.filter((v) => v.pct > 0).length;
    const down = values.filter((v) => v.pct < 0).length;
    return {
      n: values.length,
      up,
      down,
      flat: values.length - up - down,
      median: percentile(sorted.map((v) => v.pct), 0.5) ?? 0,
      mean: values.reduce((sum, v) => sum + v.pct, 0) / values.length,
      top: [...values].sort((a, b) => b.pct - a.pct).slice(0, 3),
      bottom: [...values].sort((a, b) => a.pct - b.pct).slice(0, 3),
    };
  }, [point, rows]);

  const settledMean = settled?.universe_mean ?? null;
  const settledHit = settled?.universe_hit ?? null;
  const coreMean = settled?.core_mean ?? null;
  const coreHit = settled?.core_hit ?? null;
  // 开盘前后实时温度可能还没产出（9:15 集合竞价切到实时，15 秒采样器 9:30 才开始）。
  // 这时回退到最近结算，别让整张卡变成空状态。
  const settledFallback = Boolean(live && !stats && settled);
  const score = live && stats ? stats.median : settledMean;
  const temperature = score == null ? '—' : score > 0.005 ? '偏热' : score < -0.005 ? '偏冷' : '中性';
  const temperatureColor = score == null ? 'default' : score > 0.005 ? 'red' : score < -0.005 ? 'green' : 'default';

  const titleExtra = live ? (
    <Space size={8}>
      <Tag color={stats || settledFallback ? temperatureColor : 'default'}>
        {stats || settledFallback ? temperature : '—'}
      </Tag>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        {stats
          ? `${stats.n} 只股票型 ETF · 盘中`
          : settledFallback
            ? `实时未就绪 · 最近结算 ${settled?.signal_date} → ${settled?.next_signal ?? '—'}`
            : '等待实时排名'}
      </Typography.Text>
    </Space>
  ) : (
    <Space size={8}>
      <Tag color={temperatureColor}>{temperature}</Tag>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        {settled ? `最近结算 ${settled.signal_date} → ${settled.next_signal ?? '—'}` : '等待收盘结算'}
      </Typography.Text>
    </Space>
  );

  const showSkeleton = Boolean(loading) && !stats && !settled;
  return (
    <Card size="small" loading={showSkeleton} title="市场温度" extra={titleExtra}>
      {live && stats ? (
        <Space direction="vertical" size={8} style={{ width: '100%' }}>
          <Row gutter={8}>
            <Col span={6}>
              <Statistic title="上涨" value={stats.up} suffix={`/ ${stats.n}`} valueStyle={{ color: 'var(--pentad-up)', fontSize: 20 }} />
            </Col>
            <Col span={6}>
              <Statistic title="下跌" value={stats.down} suffix={`/ ${stats.n}`} valueStyle={{ color: 'var(--pentad-down)', fontSize: 20 }} />
            </Col>
            <Col span={6}>
              <Statistic title="平盘" value={stats.flat} suffix={`/ ${stats.n}`} valueStyle={{ fontSize: 20 }} />
            </Col>
            <Col span={6}>
              <Statistic
                title="中位数"
                value={fmtSignedPct(stats.median)}
                valueStyle={{ color: returnColor(stats.median), fontSize: 20 }}
              />
            </Col>
          </Row>
          <div style={{ display: 'flex', height: 10, borderRadius: 5, overflow: 'hidden', background: 'var(--pentad-border)' }}>
            <div style={{ width: `${(stats.up / stats.n) * 100}%`, background: 'var(--pentad-up)' }} />
            <div style={{ width: `${(stats.flat / stats.n) * 100}%`, background: 'var(--pentad-flat)' }} />
            <div style={{ width: `${(stats.down / stats.n) * 100}%`, background: 'var(--pentad-down)' }} />
          </div>
          {stats.top.length > 0 && (
          <Space size={[6, 4]} wrap>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>领涨</Typography.Text>
            {stats.top.map((row) => (
              <Tag key={row.code} color="red">
                {row.code} {row.name ?? ''} {fmtSignedPct(row.pct)}
              </Tag>
            ))}
            <Typography.Text type="secondary" style={{ fontSize: 12, marginLeft: 8 }}>领跌</Typography.Text>
            {stats.bottom.map((row) => (
              <Tag key={row.code} color="green">
                {row.code} {row.name ?? ''} {fmtSignedPct(row.pct)}
              </Tag>
            ))}
          </Space>
          )}
          <Typography.Text type="secondary" style={{ fontSize: 11 }}>
            实时温度由后台每 15 秒采样全市场股票型 ETF；仅为盘中观察，收盘以正式结算为准。
          </Typography.Text>
        </Space>
      ) : settled ? (
        <Space direction="vertical" size={8} style={{ width: '100%' }}>
          <Row gutter={8}>
            <Col span={6}>
              <Statistic
                title="股票池均值"
                value={fmtSignedPct(settledMean)}
                valueStyle={{ color: returnColor(settledMean), fontSize: 20 }}
              />
            </Col>
            <Col span={6}>
              <Statistic title="上涨占比" value={fmtPct(settledHit, 1)} valueStyle={{ fontSize: 20 }} />
            </Col>
            <Col span={6}>
              <Statistic
                title="核心持仓均值"
                value={fmtSignedPct(coreMean)}
                valueStyle={{ color: returnColor(coreMean), fontSize: 20 }}
              />
            </Col>
            <Col span={6}>
              <Statistic title="核心上涨占比" value={fmtPct(coreHit, 1)} valueStyle={{ fontSize: 20 }} />
            </Col>
          </Row>
          <div style={{ display: 'flex', height: 10, borderRadius: 5, overflow: 'hidden', background: 'var(--pentad-border)' }}>
            <div style={{ width: `${(settledHit ?? 0) * 100}%`, background: 'var(--pentad-up)' }} />
            <div style={{ width: `${(1 - (settledHit ?? 0)) * 100}%`, background: 'var(--pentad-down)' }} />
          </div>
          <Typography.Text type="secondary" style={{ fontSize: 11 }}>
            {live
              ? '盘中实时温度尚未就绪，先展示最近结算；有数据后自动切换。'
              : '收盘温度用最近结算日的股票池次日收益；上涨占比 = 次日收益为正的标的占比。盘中打开页面后会切换到实时温度。'}
          </Typography.Text>
        </Space>
      ) : live ? (
        <EmptyTemperature message="暂未取得盘中涨跌数据，请稍后刷新。" />
      ) : (
        <Typography.Text type="secondary">暂无温度数据</Typography.Text>
      )}
    </Card>
  );
}
