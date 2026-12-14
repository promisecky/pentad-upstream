import { Collapse, Space, Typography } from 'antd';
import { useState } from 'react';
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
 * 2. 今天该做什么、组合怎样、盈亏从哪来、下次何时调仓；
 * 3. 盘中时，下一交易日策略使用的正式持仓（默认折叠）；
 * 4. 宏观环境；
 * 5. 排名依据（展开才加载）。
 */
export default function TodayData() {
  const [rankingsOpen, setRankingsOpen] = useState(false);
  const status = useTodayStatus();
  const macro = useTodayMacro();
  const strategy = useTodayStrategy();
  const segment = useTodaySegment();
  const isPreview = strategy.data?.mode === 'preview';
  const official = useTodayOfficial(Boolean(isPreview));
  const rankings = useTodayRankings(rankingsOpen);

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
      <MacroSnapshotCard section={macro.data} loading={macro.isLoading} error={macro.error} />
      <Collapse
        activeKey={rankingsOpen ? ['rankings'] : []}
        onChange={(keys) => setRankingsOpen(keys.length > 0)}
        items={[
          {
            key: 'rankings',
            label: (
              <Space wrap size={8}>
                <Typography.Text strong>排名依据 · 进攻 / 防御</Typography.Text>
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  展开后查看排名、持仓位置与区间涨跌
                </Typography.Text>
              </Space>
            ),
            children: (
              <RankingsSection
                section={rankings.data}
                segment={segment.data}
                held={held}
                loading={rankings.isLoading}
                error={rankings.error}
              />
            ),
          },
        ]}
      />
    </Space>
  );
}
