import { Tag, Typography } from 'antd';
import type {
  TodayPureAttackOverview,
  TodaySegment,
  TodayStrategySection,
} from '@/api/types/today';
import HoldingsCard from './HoldingsCard';
import RebalanceCard from './RebalanceCard';
import StrategyPairCard, { StrategyPairCol } from './StrategyPairCard';
import { regimeText } from './allweatherView';

import { PEER_CONFIGS, type PeerVariant } from './peerConfigs';

/**
 * 今日页纯进攻对照：当前持仓与最近一次换仓。
 * 数据来自 strategy_* 表；盘中使用与全天候同批生成的 pure_attack_preview 快照。
 */
export default function PureAttackSection({
  variant = 'pure_attack',
  section,
  segment,
  loading,
  error,
}: {
  variant?: PeerVariant;
  section?: TodayPureAttackOverview;
  segment?: TodaySegment;
  loading?: boolean;
  error?: unknown;
}) {
  const cfg = PEER_CONFIGS[variant];
  const livePreview =
    section?.strategy.mode === 'preview' ? section.strategy.preview : null;
  const strategySection: TodayStrategySection | undefined = section
    ? {
        mode: section.strategy.mode,
        source: section.strategy.source,
        as_of: section.strategy.as_of,
        data: section.strategy.mode === 'preview' ? section.strategy.preview : section.official.data,
      }
    : undefined;
  const actualRegime = livePreview?.regime ?? section?.official.data?.regime ?? null;
  const regimeTagColor =
    actualRegime === 'bear' ? 'green' : actualRegime === 'bull' ? 'red' : 'default';

  return (
    <StrategyPairCard
      title={cfg.title}
      tags={
        <>
          <Tag color={cfg.forceColor} style={{ marginInlineEnd: 0 }}>
            {cfg.forceTag}
          </Tag>
          <Tag color={regimeTagColor} style={{ marginInlineEnd: 0 }}>
            实际宏观 {regimeText(actualRegime)}
          </Tag>
        </>
      }
      note={
        <Typography.Text type="secondary">{cfg.note}</Typography.Text>
      }
    >
      <StrategyPairCol>
        <HoldingsCard
          section={section?.official}
          preview={livePreview}
          segment={segment}
          loading={loading}
          error={error}
          titlePrefix={cfg.prefix}
          strategyTag={<Tag color={cfg.forceColor}>{cfg.forceTag}</Tag>}
          strategyNote={cfg.strategyNote}
        />
      </StrategyPairCol>
      <StrategyPairCol>
        <RebalanceCard
          section={section?.rebalance}
          strategy={strategySection}
          loading={loading}
          error={error}
          titlePrefix={cfg.prefix}
          strategyTag={<Tag color={cfg.forceColor}>{cfg.forceTag}</Tag>}
        />
      </StrategyPairCol>
    </StrategyPairCard>
  );
}
