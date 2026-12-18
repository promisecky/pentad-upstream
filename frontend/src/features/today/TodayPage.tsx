import { Col, Row, Space } from 'antd';
import HoldingsCard from '@/features/today/components/HoldingsCard';
import MacroSnapshotCard from '@/features/today/components/MacroSnapshotCard';
import RankingsSection from '@/features/today/components/RankingsSection';
import RebalanceCard from '@/features/today/components/RebalanceCard';
import StrategyDecisionCard from '@/features/today/components/StrategyDecisionCard';
import TodayStatusBar from '@/features/today/components/TodayStatusBar';
import { useTodayContext, useTodayOverview } from '@/features/today/useToday';

/**
 * 今日页按用户问题组织，而不是按接口组织：
 * 1. 现在是什么时段、看到的是哪类数据；
 * 2. 宏观环境（今天市场在什么温度、breadth 是否触发阈值）；
 * 3. 今天该做什么、组合怎样、盈亏从哪来、下次何时调仓；
 * 4. 当前持仓（最新已落库正式日）与换仓情况（今日模拟/正式或最近一次换仓）左右并排；
 * 5. 排名依据（常驻展示，与策略结论同屏对照）。
 */
export default function TodayData() {
  const overview = useTodayOverview();
  const context = useTodayContext();
  const data = overview.data;
  const calendar = data?.calendar;
  const segment = context.data?.segment;

  const strategySection = data
    ? {
        mode: data.strategy.mode,
        source: data.strategy.source,
        as_of: data.strategy.as_of,
        data: data.strategy.mode === 'preview' ? data.strategy.preview : data.official.data,
      }
    : undefined;

  const held = data?.official.data?.positions?.map((position) => ({
    code: position.code,
    name: position.name,
    weight: position.weight,
  }));

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <TodayStatusBar
        status={data?.status}
        loading={overview.isLoading}
        error={overview.error}
      />
      <MacroSnapshotCard
        section={data?.macro}
        loading={overview.isLoading}
        error={overview.error}
      />
      <StrategyDecisionCard
        section={strategySection}
        segment={segment}
        status={data?.status}
        calendar={calendar}
        loading={overview.isLoading}
        error={overview.error}
      />
      <Row gutter={[16, 16]} align="stretch">
        <Col xs={24} xl={12}>
          <HoldingsCard
            section={data?.official}
            preview={data?.strategy.mode === 'preview' ? data.strategy.preview : null}
            segment={segment}
            loading={overview.isLoading}
            error={overview.error}
          />
        </Col>
        <Col xs={24} xl={12}>
          <RebalanceCard
            section={data?.rebalance}
            strategy={strategySection}
            loading={overview.isLoading}
            error={overview.error}
          />
        </Col>
      </Row>
      <RankingsSection
        section={context.data?.rankings}
        segment={segment}
        calendar={calendar}
        held={held}
        loading={context.isLoading}
        error={context.error}
      />
    </Space>
  );
}
