import type { StrategyIdKey } from '../../api/types';

export const STRATEGY_META: Record<StrategyIdKey, { label: string; color: string }> = {
  core: { label: '进攻策略', color: 'red' },
  gated: { label: '年线限制', color: 'blue' },
  defense: { label: '防御策略', color: 'orange' },
};
