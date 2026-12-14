import { Alert, Card, Collapse, Space, Tag, Typography } from 'antd';
import type { TodayOfficialSection, TodaySegment } from '@/api/types/today';
import { fmtNum, fmtPct, fmtSignedPct, returnColor } from '@/shared/format';
import { Warnings } from './AllweatherParts';
import MergedTable from './MergedTable';
import { buildMergedRows } from './mergedRows';
import { pnlUnavailable, stateTagColor, stateText } from './allweatherView';

/**
 * 盘中专用：下一交易日策略使用的正式持仓，也是最近正式日的收益归因。
 * 默认折叠，避免和上方「今日预估」争夺注意力；结算后主卡本身就是正式记录，此卡不渲染。
 */
export default function HoldingsCard({
  section,
  segment,
  loading,
  error,
}: {
  section?: TodayOfficialSection;
  segment?: TodaySegment;
  loading?: boolean;
  error?: unknown;
}) {
  if (error) {
    return <Alert type="error" showIcon message="正式持仓加载失败" description={String(error)} />;
  }
  const official = section?.data;
  if (!official) {
    return (
      <Card size="small" title="正式持仓 · 策略输入" loading={loading}>
        {loading ? null : <Typography.Text type="secondary">暂无正式记录</Typography.Text>}
      </Card>
    );
  }

  const blocked = official.data_status === 'blocked';
  const unavailable = pnlUnavailable(official.pnl, null);
  const isRebalance = Boolean(official.is_rebalance);
  const segmentReturns = !isRebalance && (segment?.trading_days ?? 0) > 1;
  const rows = buildMergedRows(official, segment, { isRebalance, segmentReturns });
  const showAction = isRebalance || (official.trades?.length ?? 0) > 0;
  const positionsCount = official.positions_count ?? official.positions?.length ?? 0;
  const period = segment?.start_date
    ? segment.mode === 'closed'
      ? `上一段 ${segment.start_date}→${segment.end_date} · ${segment.trading_days} 个交易日${
          segment.portfolio_return == null ? '' : ` · ${fmtSignedPct(segment.portfolio_return)}`
        } · 已结束`
      : segmentReturns
        ? `本段 ${segment.start_date}→${segment.end_date} · ${segment.trading_days} 个交易日${
            segment.portfolio_return == null ? '' : ` · ${fmtSignedPct(segment.portfolio_return)}`
          }`
        : null
    : null;

  return (
    <Collapse
      items={[
        {
          key: 'official',
          label: (
            <Space wrap size={8}>
              <Typography.Text strong>正式持仓 · 策略输入（{official.date} 收盘）</Typography.Text>
              <Tag>盘中不变</Tag>
              <Tag>持仓 {positionsCount} 只</Tag>
              <Tag>现金 {fmtPct(official.cash_weight, 2)}</Tag>
            </Space>
          ),
          children: (
            <>
              <Space wrap size={16} style={{ marginBottom: 8, fontSize: 12 }}>
                <span>
                  状态{' '}
                  <Tag color={blocked ? 'red' : stateTagColor(official.state)}>
                    {stateText(official.state)}
                  </Tag>
                </span>
                <span>净值 {fmtNum(official.nav, 4)}</span>
                <span>
                  当日收益{' '}
                  <b style={{ color: unavailable ? undefined : returnColor(official.day_return) }}>
                    {unavailable ? '待行情更新' : fmtSignedPct(official.day_return)}
                  </b>
                </span>
                <span>生成于 {official.created_at ?? '—'}</span>
              </Space>
              {period && (
                <Typography.Text type="secondary" style={{ display: 'block', marginBottom: 6, fontSize: 12 }}>
                  {period}
                </Typography.Text>
              )}
              <MergedTable
                rows={rows}
                isRebalance={isRebalance}
                showAction={showAction}
                showSegment={segmentReturns}
                blocked={blocked}
                unavailable={unavailable}
                positionsCount={positionsCount}
                cashWeight={official.cash_weight}
                cashWeightStart={official.cash_weight_start}
                contributionSum={official.contribution_sum}
                dayReturn={official.day_return}
                turnover={official.turnover}
              />
              <Warnings warnings={official.warnings} />
            </>
          ),
        },
      ]}
    />
  );
}
