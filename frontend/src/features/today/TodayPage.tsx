import { Space } from 'antd';
import HoldingsCard from '@/features/today/components/HoldingsCard';
import MacroSnapshotCard from '@/features/today/components/MacroSnapshotCard';
import OfficialDetailsCard from '@/features/today/components/OfficialDetailsCard';
import RankingsSection from '@/features/today/components/RankingsSection';
import StrategyDecisionCard from '@/features/today/components/StrategyDecisionCard';
import TodayStatusBar from '@/features/today/components/TodayStatusBar';
import {
  useTodayHoldings,
  useTodayMacro,
  useTodayOfficial,
  useTodayRankings,
  useTodaySegment,
  useTodayStatus,
  useTodayStrategy,
} from '@/features/today/useToday';

/**
 * 今日数据页只回答四件事：
 * 1. 今日宏观（盘中快照或最近正式事实）；
 * 2. 全天候策略今天做什么（最近正式持仓 + 盘中/正式宏观与排名）；
 * 3. 当前持仓（最近一次正式记录，盘中不变）；
 * 4. 当前排名（盘中快照或最近正式排名）。
 * 最近正式记录的收益归因/成交明细折叠在页面底部。
 */
export default function TodayData() {
  const status = useTodayStatus();
  const macro = useTodayMacro();
  const strategy = useTodayStrategy();
  const holdings = useTodayHoldings();
  const rankings = useTodayRankings();
  const official = useTodayOfficial();
  const segment = useTodaySegment();

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <TodayStatusBar status={status.data} loading={status.isLoading} error={status.error} />
      <MacroSnapshotCard section={macro.data} loading={macro.isLoading} error={macro.error} />
      <StrategyDecisionCard
        section={strategy.data}
        segment={segment.data}
        loading={strategy.isLoading}
        error={strategy.error}
      />
      <HoldingsCard
        section={holdings.data}
        segment={segment.data}
        loading={holdings.isLoading}
        error={holdings.error}
      />
      <RankingsSection
        section={rankings.data}
        segment={segment.data}
        loading={rankings.isLoading}
        error={rankings.error}
      />
      <OfficialDetailsCard section={official.data} loading={official.isLoading} error={official.error} />
    </Space>
  );
}
