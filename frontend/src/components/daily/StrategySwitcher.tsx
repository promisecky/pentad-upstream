import { Card, Col, Row, Segmented, Space, Statistic, Tag, Typography } from 'antd';
import type { StrategyKey } from './StrategyNodeDetail';
import { useDefenseBasket, useStrategyToday } from '../../hooks/useDailyPick';

const OPTIONS = [
  { label: '原始策略', value: 'core' },
  { label: '年线限制', value: 'gated' },
  { label: '策略+防御', value: 'defense' },
];

export default function StrategySwitcher({ value, onChange }: { value: StrategyKey; onChange: (v: StrategyKey) => void }) {
  const defense = useDefenseBasket();
  const today = useStrategyToday(value);
  const d = defense.data;
  const state = today.data?.state?.state;
  const breadth = d?.breadth60;
  const below = d?.hs300_below_ma250;
  const risk = d?.risk;
  const stateTag =
    value === 'gated'
      ? state === 'cash'
        ? { color: 'red', text: '年线下方 · 空仓' }
        : { color: 'green', text: '年线上方 · 执行' }
      : value === 'defense'
        ? state === 'defense'
          ? { color: 'orange', text: '防御中 · 40/60' }
          : { color: 'green', text: '正常 · 沿用原始' }
        : { color: 'blue', text: '节点 top5' };

  return (
    <Card size="small">
      <Row gutter={[16, 8]} align="middle">
        <Col xs={24} md={6}>
          <Typography.Text type="secondary">宏观状态</Typography.Text>
          <div style={{ marginTop: 4 }}>
            <Tag color={risk ? 'red' : 'green'} style={{ fontSize: 14, padding: '2px 10px' }}>
              {risk ? '防御条件成立' : '防御条件不成立'}
            </Tag>
          </div>
        </Col>
        <Col xs={12} md={5}>
          <Statistic
            title="breadth60"
            value={breadth == null ? '—' : (breadth * 100).toFixed(1)}
            suffix="%"
            valueStyle={{ color: risk ? 'var(--pentad-up)' : 'var(--pentad-down)', fontSize: 26 }}
          />
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>阈值 30.0%</Typography.Text>
        </Col>
        <Col xs={12} md={5}>
          <Statistic
            title="沪深300 / MA250"
            value={below == null ? '—' : below ? '下方' : '上方'}
            valueStyle={{ color: below ? 'var(--pentad-up)' : 'var(--pentad-down)', fontSize: 26 }}
          />
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>趋势门控</Typography.Text>
        </Col>
        <Col xs={24} md={8}>
          <Space wrap align="center">
            <Typography.Text strong>策略视图</Typography.Text>
            <Segmented options={OPTIONS} value={value} onChange={(v) => onChange(v as StrategyKey)} />
            <Tag color={stateTag.color} style={{ fontSize: 13 }}>{stateTag.text}</Tag>
          </Space>
          <div style={{ marginTop: 4 }}>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              风险条件：breadth60 &lt; 30% 且沪深300 在 MA250 下方
            </Typography.Text>
          </div>
        </Col>
      </Row>
    </Card>
  );
}
