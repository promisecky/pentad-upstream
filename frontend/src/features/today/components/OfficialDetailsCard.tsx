import { Alert, Card, Collapse, Empty, Space, Tag, Typography } from 'antd';
import type { TodayOfficialSection } from '@/api/types/today';
import { AllweatherSummary, PnlTable, TradesTable, Warnings } from './AllweatherParts';
import { pnlUnavailable, statusMeta } from './allweatherView';

/** 最近一次正式记录的明细；默认折叠，避免和四张主卡争夺注意力。 */
export default function OfficialDetailsCard({
  section,
  loading,
  error,
}: {
  section?: TodayOfficialSection;
  loading?: boolean;
  error?: unknown;
}) {
  if (error) {
    return <Alert type="error" showIcon message="最近正式记录加载失败" description={String(error)} />;
  }
  const official = section?.data;
  if (!official) {
    if (!loading) return null;
    return (
      <Card size="small" title="最近正式记录明细" loading>
        <Empty description="暂无正式记录" />
      </Card>
    );
  }

  const status = statusMeta(official.data_status);
  const blocked = official.data_status === 'blocked';
  const unavailable = pnlUnavailable(official.pnl, null);

  return (
    <Collapse
      items={[
        {
          key: 'official',
          label: (
            <Space wrap size={8}>
              <Typography.Text strong>最近正式记录明细</Typography.Text>
              <Tag color="green">已落库</Tag>
              <Tag>记录日 {official.date}</Tag>
              <Tag color={official.data_status === 'ok' ? 'default' : status.color}>数据{status.text}</Tag>
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                净值 / 收益归因 / 当日成交
              </Typography.Text>
            </Space>
          ),
          children: (
            <Space direction="vertical" size={16} style={{ width: '100%' }}>
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                这是 {official.date} 盘后结算的正式记录，用于解释当日收益与成交；当前持仓和下一交易日策略见上方卡片。
              </Typography.Text>
              <AllweatherSummary
                state={official.state}
                stateBefore={official.state_before}
                regime={official.regime}
                nav={official.nav}
                navStart={official.nav_start}
                dayReturn={official.day_return}
                dayReturnTitle={official.is_rebalance ? '当日收益（换仓前）' : '当日收益'}
                unavailable={unavailable}
              />
              <Space wrap size={12} style={{ fontSize: 12 }}>
                <span>
                  是否调仓：
                  {official.is_rebalance ? <Tag color="gold">调仓</Tag> : <Tag>未调仓</Tag>}
                </span>
                <span>
                  {official.is_rebalance ? '本次调仓日' : '上次调仓'}：
                  {official.last_rebalance_date ?? '—'}
                </span>
                <span>
                  距上次调仓：
                  {official.days_since_rebalance == null
                    ? '—'
                    : `${official.days_since_rebalance} 个交易日`}
                </span>
                <span>生成于 {official.created_at ?? '—'}</span>
              </Space>
              <Warnings warnings={official.warnings} />
              <PnlTable
                rows={official.pnl}
                contributionSum={official.contribution_sum}
                dayReturn={official.day_return}
                cashWeightStart={official.cash_weight_start}
                blocked={blocked}
                subtitle="含当日收盘卖出的标的"
              />
              <TradesTable
                title="当日成交"
                trades={official.trades}
                isRebalance={official.is_rebalance}
                blocked={blocked}
                cashWeight={official.cash_weight}
                turnover={official.turnover}
                mode="official"
              />
            </Space>
          ),
        },
      ]}
    />
  );
}
