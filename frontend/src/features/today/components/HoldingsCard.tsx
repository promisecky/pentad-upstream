import { Alert, Card, Col, Empty, Row, Space, Tag, Typography } from 'antd';
import type { TodayHoldingsSection, TodaySegment } from '@/api/types/today';
import { fmtPct } from '@/shared/format';
import { HoldingsTable, PnlTable } from './AllweatherParts';
import { stateTagColor, stateText } from './allweatherView';

function segmentReturnMap(segment?: TodaySegment): Record<string, number> | undefined {
  if (!segment?.start_date) return undefined;
  const out: Record<string, number> = {};
  for (const [code, item] of Object.entries(segment.by_code)) {
    out[code] = item.return;
  }
  return out;
}

/**
 * 当前持仓卡同时回答两个问题：
 * 1. 最近正式日的收益归因——按开盘前（换仓前）持仓计算；
 * 2. 收盘后的当前持仓（换仓后）——下一交易日策略的输入。
 * 换仓日这两组标的会不同，收盘后到下一交易日盘前复盘时必须分开看。
 */
export default function HoldingsCard({
  section,
  segment,
  loading,
  error,
}: {
  section?: TodayHoldingsSection;
  segment?: TodaySegment;
  loading?: boolean;
  error?: unknown;
}) {
  if (error) {
    return <Alert type="error" showIcon message="当前持仓加载失败" description={String(error)} />;
  }
  const official = section?.data;
  if (!official) {
    return (
      <Card size="small" title="当前持仓与最近收益 · 策略输入" loading={loading}>
        <Empty description="暂无正式持仓记录" />
      </Card>
    );
  }

  const blocked = official.data_status === 'blocked';
  const isRebalance = Boolean(official.is_rebalance);
  const preCount = official.pnl?.length ?? 0;
  const postCount = official.positions_count ?? official.positions?.length ?? 0;
  const segmentReturns = segmentReturnMap(segment);
  const closedSegment = segment?.mode === 'closed';
  const segmentLabel = '本段涨跌';
  const segmentTotalLabel = '本段组合收益';
  const segmentWindow = segment?.start_date
    ? `${segment.start_date} → ${segment.end_date} · ${segment.trading_days} 个交易日`
    : undefined;

  return (
    <Card
      size="small"
      title="当前持仓与最近收益 · 策略输入"
      extra={
        <Space wrap size={6}>
          <Tag color="green">最近正式记录</Tag>
          <Tag>记录日 {official.date}</Tag>
          <Tag color={blocked ? 'red' : stateTagColor(official.state)}>{stateText(official.state)}</Tag>
          {isRebalance && <Tag color="gold">换仓日</Tag>}
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            盘中不变
          </Typography.Text>
        </Space>
      }
    >
      <Typography.Paragraph type="secondary" style={{ marginTop: 0, fontSize: 12 }}>
        本卡展示最近正式记录日（{official.date}）的收益归因（开盘前持仓）和收盘后持仓，不是今日盘中数据；今日盘中持仓与涨跌见上方策略卡。
        当前持仓是全天候策略的输入，盘中不随行情变化；收益归因使用的 ETF 可能与当前持仓不同。
      </Typography.Paragraph>
      <Space wrap size={16} style={{ marginBottom: 8, fontSize: 12 }}>
        <span>当前持仓：{postCount} 只</span>
        <span>现金：{fmtPct(official.cash_weight, 2)}</span>
        <span>开盘前现金：{fmtPct(official.cash_weight_start, 2)}</span>
        <span>调仓日：{isRebalance ? `是（${official.date}）` : '否'}</span>
        <span>上次调仓：{official.last_rebalance_date ?? '—'}</span>
        {segment?.start_date && (
          <span>
            区间：{segment.start_date} → {segment.end_date} · {segment.trading_days} 个交易日
          </span>
        )}
      </Space>

      {isRebalance && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12 }}
          message={`最近正式日 ${official.date} 是换仓日`}
          description={`收益归因使用换仓前持仓（${preCount} 只），当前持仓是换仓后结果（${postCount} 只，现金 ${fmtPct(
            official.cash_weight,
            2,
          )}）。收盘后到下一交易日盘前复盘时，左边看换仓前收益，右边看换仓后持仓。`}
        />
      )}

      <Row gutter={[20, 20]}>
        <Col xs={24} xl={12}>
          <PnlTable
            title="最近正式日收益归因"
            subtitle={`${official.date} 开盘前持仓${isRebalance ? '（换仓前）' : ''}；含当日收盘卖出的标的`}
            rows={official.pnl}
            contributionSum={official.contribution_sum}
            dayReturn={official.day_return}
            cashWeightStart={official.cash_weight_start}
            blocked={blocked}
            segmentReturns={closedSegment ? segmentReturns : undefined}
            segmentLabel={segmentLabel}
            segmentTotal={segment?.portfolio_return}
            segmentTotalLabel={segmentTotalLabel}
            segmentWindow={segmentWindow}
          />
        </Col>
        <Col xs={24} xl={12}>
          <HoldingsTable
            title={
              isRebalance
                ? `当前持仓（${official.date} 换仓后）`
                : `当前持仓（${official.date} 收盘）`
            }
            positions={official.positions}
            cashWeight={official.cash_weight}
            blocked={blocked}
            segmentReturns={segment?.mode === 'current' ? segmentReturns : undefined}
            segmentLabel={segmentLabel}
          />
          <Typography.Text type="secondary" style={{ display: 'block', marginTop: 6, fontSize: 12 }}>
            {closedSegment
              ? '当前持仓为新仓，尚无区间收益；刚结束区间的涨跌见左侧归因表。'
              : segmentWindow
                ? `本段涨跌区间 ${segmentWindow}，非今日盘中；今日盘中收益见上方策略卡。`
                : `本表为最近正式记录日（${official.date}）收盘数据，非今日盘中。`}
          </Typography.Text>
        </Col>
      </Row>
    </Card>
  );
}
