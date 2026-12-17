import { Col, Row, Space } from 'antd';
import HoldingsCard from '@/features/today/components/HoldingsCard';
import MacroSnapshotCard from '@/features/today/components/MacroSnapshotCard';
import RankingsSection from '@/features/today/components/RankingsSection';
import RebalanceCard from '@/features/today/components/RebalanceCard';
import StrategyDecisionCard from '@/features/today/components/StrategyDecisionCard';
import TodayStatusBar from '@/features/today/components/TodayStatusBar';
import {
  useTodayHoldings,
  useTodayMacro,
  useTodayRankings,
  useTodayRebalance,
  useTodaySegment,
  useTodayStatus,
  useTodayStrategy,
} from '@/features/today/useToday';

/**
 * 今日页按用户问题组织，而不是按接口组织：
 * 1. 现在是什么时段、看到的是哪类数据；
 * 2. 宏观环境（今天市场在什么温度、breadth 是否触发阈值）；
 * 3. 今天该做什么、组合怎样、盈亏从哪来、下次何时调仓；
 * 4. 当前持仓（最新已落库正式日）与换仓情况（今日模拟/正式或最近一次换仓）左右并排；
 * 5. 排名依据（常驻展示，与策略结论同屏对照）。
 */
export default function TodayData() {
  const status = useTodayStatus();
  const macro = useTodayMacro();
  const strategy = useTodayStrategy();
  const segment = useTodaySegment();
  const holdings = useTodayHoldings();
  const rebalance = useTodayRebalance();
  const rankings = useTodayRankings();

  const held = holdings.data?.data?.positions?.map((position) => ({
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
      <Row gutter={[16, 16]} align="stretch">
        <Col xs={24} xl={12}>
          <HoldingsCard
            section={holdings.data}
            loading={holdings.isLoading}
            error={holdings.error}
          />
        </Col>
        <Col xs={24} xl={12}>
          <RebalanceCard
            section={rebalance.data}
            loading={rebalance.isLoading}
            error={rebalance.error}
          />
        </Col>
      </Row>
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
