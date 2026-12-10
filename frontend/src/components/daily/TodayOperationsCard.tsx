import { Card, Col, Row, Space, Tag, Typography } from 'antd';
import type { ReactNode } from 'react';
import type {
  DailyLive,
  LiveCoreActions,
  StrategyEntityToday,
  StrategyIdKey,
  StrategyOverview,
  StrategyPlan,
  StrategyPlanItem,
} from '../../api/types';
import { fmtPct } from '../common/format';
import StrategyStateTag from './StrategyStateTag';
import TodayNodeCountdown from './TodayNodeCountdown';
import { STRATEGY_META } from './strategyMeta';

function PlanSummary({ plan, live = false }: { plan: StrategyPlan; live?: boolean }) {
  const buys = plan.buy;
  const sells = plan.sell;
  const noMoves = buys.length === 0 && sells.length === 0;
  return (
    <Space direction="vertical" size={2} style={{ width: '100%', marginTop: 4 }}>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        {live ? '盘中计划' : '节点动作'}
        {live ? '（收盘确认）' : ''}：买 {buys.length} · 卖 {sells.length} · 持有 {plan.hold.length}
        {noMoves ? ' · 无买卖' : ''}
      </Typography.Text>
      {buys.length > 0 && (
        <Typography.Text type="secondary" style={{ fontSize: 11, lineHeight: 1.7 }}>
          买入：
          {buys.map((item: StrategyPlanItem) => (
            <Tag key={`buy-${item.code}`} color="red" style={{ marginInlineStart: 4 }}>
              {item.code} {item.name ?? ''}
              {item.weight != null ? ` ${fmtPct(item.weight, 0)}` : ''}
            </Tag>
          ))}
        </Typography.Text>
      )}
      {sells.length > 0 && (
        <Typography.Text type="secondary" style={{ fontSize: 11, lineHeight: 1.7 }}>
          卖出：
          {sells.map((item: StrategyPlanItem) => (
            <Tag key={`sell-${item.code}`} color="green" style={{ marginInlineStart: 4 }}>
              {item.code} {item.name ?? ''}
            </Tag>
          ))}
        </Typography.Text>
      )}
    </Space>
  );
}

function statusTag(
  strategy: StrategyEntityToday,
  plan: StrategyPlan | null,
  liveActions: LiveCoreActions | null,
): ReactNode {
  if (liveActions) return <Tag color="processing">盘中预估 · 收盘确认</Tag>;
  const code = strategy.action?.code;
  if (code === 'rebalance_pending' || code === 'defense_rebalance_pending') {
    return <Tag color="gold">节点 {plan?.node_date ?? strategy.action?.next_node ?? '—'} · 账本待推进</Tag>;
  }
  if (code === 'defense_trigger_pending') return <Tag color="orange">待触发</Tag>;
  if (code === 'defense_locked') return <Tag color="orange">锁定中</Tag>;
  if (code === 'defense_recover_pending') return <Tag color="blue">待恢复</Tag>;
  if (code === 'cash' || strategy.state.state === 'cash') return <Tag>现金 100%</Tag>;
  if (plan?.pending) return <Tag color="gold">节点 {plan.node_date} · 账本待推进</Tag>;
  if (plan) return <Tag color="green">节点 {plan.node_date} · 已入账</Tag>;
  return <Tag>持有至下一节点</Tag>;
}

function StrategyOperation({
  id,
  strategy,
  live,
  livePreview,
  plan,
  nextNode,
}: {
  id: StrategyIdKey;
  strategy: StrategyEntityToday;
  live?: DailyLive | null;
  /** 与排名表同一份快照的换仓预估；优先于 60 秒轻量预演。 */
  livePreview?: LiveCoreActions | null;
  plan: StrategyPlan | null;
  nextNode?: string | null;
}) {
  const meta = STRATEGY_META[id];
  const preview = livePreview ?? (live?.live && live.actions && live.rebalance ? live.actions : null);
  const previewSignal = preview?.signal_date ?? live?.signal_date;
  const liveActions: LiveCoreActions | null =
    id === 'core' && preview && preview.mode !== 'hold' && plan?.node_date !== previewSignal ? preview : null;
  const defenseNormal =
    id === 'defense' &&
    strategy.state.state === 'normal' &&
    strategy.action?.code === 'hold' &&
    !plan?.pending;
  const isCash = strategy.state.state === 'cash';
  const planLabel = plan
    ? plan.pending
      ? `最近节点 ${plan.node_date}（执行日 ${plan.trade_date}）`
      : `最近节点 ${plan.node_date} · 已入账`
    : null;

  return (
    <div>
      <Space size={6} wrap style={{ marginBottom: 4 }}>
        <Tag color={meta.color}>{meta.label}</Tag>
        <StrategyStateTag strategy={strategy} />
        {statusTag(strategy, plan, liveActions)}
      </Space>

      {defenseNormal ? (
        <Typography.Text type="secondary" style={{ display: 'block', fontSize: 12, marginTop: 6 }}>
          正常期沿用进攻策略的持仓与计划；触发防御后在这里单独显示防御动作。下一节点 {nextNode ?? '—'}。
        </Typography.Text>
      ) : isCash ? (
        <Typography.Text type="secondary" style={{ display: 'block', fontSize: 12, marginTop: 6 }}>
          当前全部现金；等待沪深300回到 MA250 上方。
        </Typography.Text>
      ) : (
        <>
          {plan ? (
            <div style={{ marginTop: 4 }}>
              <Space size={6} wrap>
                <Typography.Text type="secondary" style={{ fontSize: 11 }}>{planLabel}</Typography.Text>
              </Space>
              <PlanSummary plan={plan} />
            </div>
          ) : (
            <Typography.Text type="secondary" style={{ display: 'block', fontSize: 12, marginTop: 6 }}>
              暂无节点成交明细；以当前状态和下一节点为准。
            </Typography.Text>
          )}
          {liveActions && (
            <div style={{ marginTop: 6 }}>
              <PlanSummary
                plan={{
                  node_date: live?.signal_date ?? '',
                  trade_date: live?.signal_date ?? '',
                  state_node: live?.last_node ?? null,
                  pending: false,
                  hold: liveActions.hold,
                  buy: liveActions.buy,
                  sell: liveActions.sell,
                }}
                live
              />
              {liveActions.note && (
                <Typography.Text type="secondary" style={{ display: 'block', fontSize: 11, marginTop: 2 }}>
                  {liveActions.note}
                  {liveActions.as_of ? ` · 快照 ${liveActions.as_of.slice(11, 19)}` : ''}
                </Typography.Text>
              )}
            </div>
          )}
          <Typography.Text type="secondary" style={{ display: 'block', fontSize: 12, marginTop: 6 }}>
            下一步：{strategy.action?.label ?? `持有至下一节点 ${nextNode ?? '—'}`}
          </Typography.Text>
        </>
      )}
    </div>
  );
}

/** 今日操作与计划：把后端 action 状态、最近节点动作、盘中预估集中到一处。 */
export default function TodayOperationsCard({
  overview,
  live,
  livePreview,
  updatedAt,
}: {
  overview: StrategyOverview;
  live?: DailyLive | null;
  livePreview?: LiveCoreActions | null;
  updatedAt: number;
}) {
  const order: StrategyIdKey[] = ['core', 'defense'];
  return (
    <Card
      size="small"
      title="今日操作与计划"
      extra={
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          最近节点 {overview.latest_node ?? '—'} · 下一节点 {overview.next_node ?? '—'}
        </Typography.Text>
      }
    >
      <div style={{ marginBottom: 10 }}>
        <TodayNodeCountdown overview={overview} updatedAt={updatedAt} />
      </div>
      <Row gutter={[16, 12]}>
        {order.map((id) => (
          <Col xs={24} lg={12} key={id}>
            <StrategyOperation
              id={id}
              strategy={overview.strategies[id]}
              live={live}
              livePreview={livePreview}
              plan={overview.strategies[id].plan ?? null}
              nextNode={overview.next_node}
            />
          </Col>
        ))}
      </Row>
      <Typography.Text type="secondary" style={{ display: 'block', fontSize: 11, marginTop: 10 }}>
        节点在决策日收盘同时完成买卖；「账本待推进」表示日度账本尚未切换到该节点，不是订单未成交。盘中计划仅为预估，收盘确认。
      </Typography.Text>
    </Card>
  );
}
