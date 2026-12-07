import { Badge, Button, Card, Col, Row, Space, Tag, Typography } from 'antd';
import type { DailyLive, StrategyOverview } from '../../api/types';
import { useNow } from '../../hooks/useNow';

function pad(value: number): string {
  return String(value).padStart(2, '0');
}

function Clock() {
  const now = useNow();
  const date = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
  const time = `${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`;
  const weekday = ['日', '一', '二', '三', '四', '五', '六'][now.getDay()];
  return (
    <div>
      <div style={{ fontSize: 22, fontWeight: 600, fontVariantNumeric: 'tabular-nums', lineHeight: 1.2 }}>
        {time}
      </div>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        {date} 星期{weekday}
      </Typography.Text>
    </div>
  );
}

/** 今日顶部状态条：当前时钟、交易状态、行情时点、最近/下一节点、手动刷新。 */
export default function LiveStatusBar({
  overview,
  live,
  quoteAsOf,
  refreshedAt,
  refreshing,
  onRefresh,
  embedded = false,
}: {
  overview: StrategyOverview;
  live?: DailyLive;
  quoteAsOf?: string | null;
  refreshedAt?: string | null;
  refreshing: boolean;
  onRefresh: () => void;
  embedded?: boolean;
}) {
  const liveOn = Boolean(live?.live);
  const statusText = liveOn ? '盘中实时' : live?.reason ?? (live?.is_trading ? '交易中' : '非交易时段');
  const dataText = live?.as_of
    ? `行情 ${live.as_of}`
    : live?.last_day
      ? `最近收盘 ${live.last_day}`
      : `数据日 ${overview.as_of ?? '—'}`;
  const rebalance = liveOn ? (live?.rebalance ? '今日换仓节点' : '今日非换仓日') : null;

  const content = (
    <Row gutter={[16, 8]} align="middle">
      <Col xs={24} md={7}>
        <Clock />
      </Col>
      <Col xs={24} md={10}>
        <Space size={8} wrap>
          <Badge status={liveOn ? 'processing' : 'default'} text={<Typography.Text strong>{statusText}</Typography.Text>} />
          {rebalance && <Tag color={live?.rebalance ? 'gold' : 'default'}>{rebalance}</Tag>}
          <Typography.Text type="secondary">{dataText}</Typography.Text>
          {quoteAsOf && <Typography.Text type="secondary">行情快照 {quoteAsOf}</Typography.Text>}
        </Space>
        <div style={{ marginTop: 4 }}>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            最近节点 {overview.latest_node ?? '—'} · 下一节点 {overview.next_node ?? '—'}
          </Typography.Text>
        </div>
      </Col>
      <Col xs={24} md={7} style={{ textAlign: 'right' }}>
        <Space size={8}>
          {refreshedAt && (
            <Typography.Text type="secondary" style={{ fontSize: 11 }}>
              上次刷新 {refreshedAt.slice(11, 19)}
            </Typography.Text>
          )}
          <Button size="small" loading={refreshing} onClick={onRefresh}>
            刷新行情
          </Button>
        </Space>
      </Col>
    </Row>
  );
  return embedded ? content : <Card size="small">{content}</Card>;
}
