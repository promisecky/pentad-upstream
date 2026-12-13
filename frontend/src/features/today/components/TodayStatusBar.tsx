import { Alert, Card, Empty, Space, Tag, Typography } from 'antd';
import type { TodayMode, TodaySession, TodayStatus } from '@/api/types/today';

const SESSION_META: Record<TodaySession, { text: string; color: string }> = {
  pre_open: { text: '盘前', color: 'default' },
  open: { text: '交易中', color: 'processing' },
  lunch: { text: '午间休市', color: 'gold' },
  closed: { text: '已收盘', color: 'default' },
  non_trading: { text: '非交易日', color: 'default' },
};

const MODE_META: Record<TodayMode, { text: string; color: string }> = {
  settled: { text: '今日已结算', color: 'green' },
  intraday: { text: '盘中快照', color: 'processing' },
  pending_settlement: { text: '盘后待结算', color: 'gold' },
  carried: { text: '沿用上一交易日', color: 'gold' },
};

function sampleText(status: TodayStatus): string | null {
  if (!status.sampling_active || status.next_sample_at_ms == null) return null;
  const time = new Date(status.next_sample_at_ms).toLocaleTimeString('zh-CN', { hour12: false });
  return `下一次采样 ${time}（每 ${status.sample_interval_sec ?? 15} 秒）`;
}

/** 今日页顶部时间条：先告诉用户现在看到的是哪一天、哪一种数据。 */
export default function TodayStatusBar({
  status,
  loading,
  error,
}: {
  status?: TodayStatus;
  loading?: boolean;
  error?: unknown;
}) {
  if (error) {
    return <Alert type="error" showIcon message="今日状态加载失败" description={String(error)} />;
  }
  if (!status) {
    return (
      <Card size="small" loading={loading} title="数据时间状态">
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无状态数据" />
      </Card>
    );
  }
  const session = SESSION_META[status.session] ?? SESSION_META.non_trading;
  const mode = MODE_META[status.mode] ?? MODE_META.carried;
  const nextSample = sampleText(status);

  return (
    <Card size="small" title="数据时间状态" loading={loading}>
      <Space wrap size={[16, 8]} align="center">
        <Typography.Text strong>服务器时间 {status.server_now}</Typography.Text>
        <Tag color={session.color}>{session.text}</Tag>
        <Tag color={mode.color}>{mode.text}</Tag>
        {status.settlement_pending && <Tag color="gold">盘后待结算</Tag>}
        <Typography.Text type="secondary">正式记录 {status.official_date ?? '—'}</Typography.Text>
        <Typography.Text type="secondary">数据日 {status.data_date ?? '—'}</Typography.Text>
        <Typography.Text type="secondary">
          快照 {status.snapshot_at ?? status.snapshot_date ?? '—'}
        </Typography.Text>
        {nextSample && <Typography.Text type="secondary">{nextSample}</Typography.Text>}
      </Space>
      <Typography.Paragraph type="secondary" style={{ margin: '8px 0 0', fontSize: 12 }}>
        宏观与策略预估按盘中采样刷新，排名快照每 {status.ranking_interval_sec} 秒生成一次；已结算数据不再变化。
        持仓始终取自最近一次正式记录，盘中不变。
      </Typography.Paragraph>
    </Card>
  );
}
