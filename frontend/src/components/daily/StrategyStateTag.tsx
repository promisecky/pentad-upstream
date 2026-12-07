import { Tag } from 'antd';
import type { StrategyEntityToday } from '../../api/types';

export default function StrategyStateTag({ strategy }: { strategy: StrategyEntityToday }) {
  if (strategy.state.state === 'cash') return <Tag color="red">空仓</Tag>;
  if (strategy.state.state === 'defense') return <Tag color="orange">防御中</Tag>;
  return <Tag color="green">正常</Tag>;
}
