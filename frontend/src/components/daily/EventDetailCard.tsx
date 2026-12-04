import { Card, Space, Table, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useState } from 'react';
import type { StrategyEntityEvent, StrategyEntityTrade } from '../../api/types';
import { useStrategyTrades } from '../../hooks/useDailyPick';
import { fmtNum } from '../common/format';
import ExpandedKline from './ExpandedKline';

/** 事件明细只需要代码/名称/权重; 新旧两种持仓类型都能传入。 */
export interface EventHolding {
  code: string;
  name: string | null;
  weight: number;
}

function actionTag(action: string) {
  return <Tag color={action === 'buy' ? 'red' : action === 'sell' ? 'blue' : 'default'}>{action === 'buy' ? '买入' : action === 'sell' ? '卖出' : '持有'}</Tag>;
}

const tradeColumns: ColumnsType<StrategyEntityTrade> = [
  { title: '代码', dataIndex: 'code', width: 82 },
  { title: '名称', dataIndex: 'name', render: (v: string | null) => v ?? '—' },
  { title: '动作', dataIndex: 'action', width: 76, render: (v: string) => actionTag(v) },
  { title: '权重', dataIndex: 'weight', width: 82, align: 'right', render: (v: number | null) => (v == null ? '—' : `${(v * 100).toFixed(1)}%`) },
  { title: '价格', dataIndex: 'price', width: 84, align: 'right', render: (v: number | null) => fmtNum(v, 3) },
];

export default function EventDetailCard({ event, holdings }: { event: StrategyEntityEvent; holdings: EventHolding[] }) {
  const [expanded, setExpanded] = useState<string | null>(null);
  const trades = useStrategyTrades('defense', event.event_date, event.event_date);
  const exitDate = event.return_end ?? event.node_date;
  return (
    <Card size="small" title={`周中触发 · ${event.event_date}`} extra={<Tag color="orange">非 5 日节点</Tag>}>
      <Typography.Paragraph style={{ marginBottom: 8 }}>
        收盘确认风险条件后：卖出原始策略，买入防御篮子；锁定到下一节点 {event.node_date ?? '—'}。
        {event.return != null && <span> 防御段收益 <b>{(event.return * 100).toFixed(2)}%</b>。</span>}
      </Typography.Paragraph>
      <Typography.Text type="secondary">交易记录</Typography.Text>
      <Table<StrategyEntityTrade>
        style={{ marginTop: 6 }}
        size="small"
        rowKey={(r) => `${r.trade_date}-${r.code}-${r.action}`}
        columns={tradeColumns}
        dataSource={trades.data?.trades ?? []}
        loading={trades.isLoading}
        pagination={false}
        scroll={{ x: 520 }}
      />
      <Typography.Text type="secondary" style={{ display: 'block', marginTop: 12 }}>防御持仓 K 线（触发日 → 节点）</Typography.Text>
      <Table<EventHolding>
        style={{ marginTop: 6 }}
        size="small"
        rowKey="code"
        dataSource={holdings}
        pagination={false}
        columns={[
          { title: '代码', dataIndex: 'code', width: 82 },
          { title: '名称', dataIndex: 'name' },
          { title: '权重', dataIndex: 'weight', width: 82, align: 'right', render: (v: number) => `${(v * 100).toFixed(1)}%` },
        ]}
        expandable={{
          expandedRowKeys: expanded ? [expanded] : [],
          onExpand: (open, row) => setExpanded(open ? row.code : null),
          expandRowByClick: true,
          expandedRowRender: (row) => (
            <ExpandedKline code={row.code} nodeDate={event.event_date} entryDate={event.event_date} exitDate={exitDate ?? undefined} />
          ),
        }}
      />
      <Space size={8} style={{ marginTop: 8 }}>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>触发段：{event.event_date} → {exitDate ?? '—'}</Typography.Text>
      </Space>
    </Card>
  );
}
