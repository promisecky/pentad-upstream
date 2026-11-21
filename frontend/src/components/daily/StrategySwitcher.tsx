import { Card, Segmented, Space, Tag, Typography } from 'antd';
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
  const state = today.data?.state?.state;
  const tag =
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
      <Space wrap align="center">
        <Typography.Text strong>策略视图</Typography.Text>
        <Segmented options={OPTIONS} value={value} onChange={(v) => onChange(v as StrategyKey)} />
        <Tag color={tag.color}>{tag.text}</Tag>
        {defense.data && (
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            宏观：breadth60 {defense.data.breadth60 == null ? '—' : (defense.data.breadth60 * 100).toFixed(1)}% · MA250 {defense.data.hs300_below_ma250 ? '下方' : '上方'}
          </Typography.Text>
        )}
      </Space>
    </Card>
  );
}
