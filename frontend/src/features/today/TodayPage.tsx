import { Space } from 'antd';
import type { TodayOfficial } from '@/api/types/today';
import HoldingsCard from '@/features/today/components/HoldingsCard';
import MacroSnapshotCard from '@/features/today/components/MacroSnapshotCard';
import RankingsSection from '@/features/today/components/RankingsSection';
import StrategyDecisionCard from '@/features/today/components/StrategyDecisionCard';
import TodayStatusBar from '@/features/today/components/TodayStatusBar';
import {
  useTodayMacro,
  useTodayOfficial,
  useTodayRankings,
  useTodaySegment,
  useTodayStatus,
  useTodayStrategy,
} from '@/features/today/useToday';

/**
 * 今日页按用户问题组织，而不是按接口组织：
 * 1. 现在是什么时段、看到的是哪类数据；
 * 2. 宏观环境（今天市场在什么温度、breadth 是否触发阈值）；
 * 3. 今天该做什么、组合怎样、盈亏从哪来、下次何时调仓；
 * 4. 盘中时，下一交易日策略使用的正式持仓（默认折叠）；
 * 5. 排名依据（常驻展示，与策略结论同屏对照）。
 */
export default function TodayData() {
  const status = useTodayStatus();
  const macro = useTodayMacro();
  const strategy = useTodayStrategy();
  const segment = useTodaySegment();
  const isPreview = strategy.data?.mode === 'preview';
  const official = useTodayOfficial(Boolean(isPreview));
  const rankings = useTodayRankings();

  const heldPositions = isPreview
    ? official.data?.data?.positions
    : (strategy.data?.data as TodayOfficial | null | undefined)?.positions;
  const held = heldPositions?.map((position) => ({
    code: position.code,
    name: position.name,
    weight: position.weight,
  }));

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <TodayStatusBar status={status.data} loading={status.isLoading} error={status.error} />
      <MacroSnapshotCard section={macro.data} loading={macro.isLoading} error={macro.error} />
      <StrategyDecisionCard
        section={strategy.data}
        segment={segment.data}
        status={status.data}
        loading={strategy.isLoading}
        error={strategy.error}
      />
      {isPreview && (
        <HoldingsCard
          section={official.data}
          segment={segment.data}
          loading={official.isLoading}
          error={official.error}
        />
      )}
      <RankingsSection
        section={rankings.data}
        segment={segment.data}
        held={held}
        loading={rankings.isLoading}
        error={rankings.error}
      />
    </Space>
  );
}
