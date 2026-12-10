import { Card, Col, Row, Space, Tag, Tooltip, Typography } from 'antd';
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
import { fmtNum, fmtPct, fmtSignedPct, returnColor } from '../common/format';
import StrategyStateTag from './StrategyStateTag';
import TodayNodeCountdown from './TodayNodeCountdown';
import { STRATEGY_META } from './strategyMeta';

function planWeightText(weight: number | null | undefined): string {
  // 核心是整 20% 等权；防御 40/60 反波动权重常有小数，保留 1 位避免合计显示成 101%。
  return fmtPct(weight, weight != null && weight < 0.2 ? 1 : 0);
}

function PlanMoveRow({ item, action }: { item: StrategyPlanItem; action: 'buy' | 'sell' | 'trim' }) {
  const weight = item.weight ?? item.prev_weight;
  const label = action === 'buy' ? '买入' : action === 'sell' ? '卖出' : '减仓';
  const color = action === 'buy' ? 'red' : action === 'sell' ? 'green' : 'orange';
  const weightText =
    action === 'trim' && item.prev_weight != null && item.target_weight != null
      ? `${planWeightText(item.prev_weight)}→${planWeightText(item.target_weight)}`
      : weight != null
        ? planWeightText(weight)
        : null;
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 11, lineHeight: '20px', flexWrap: 'wrap' }}>
      <Tag color={color} style={{ marginInlineEnd: 0 }}>
        {label}
      </Tag>
      <span>
        {item.code} {item.name ?? ''}
      </span>
      {weightText != null && <span style={{ color: 'var(--pentad-muted)' }}>{weightText}</span>}
      {item.day_return != null && (
        <Tooltip title="换仓日该标的自身的涨跌，不是策略持有收益">
          <span style={{ color: returnColor(item.day_return) }}>{fmtSignedPct(item.day_return)}</span>
        </Tooltip>
      )}
      {item.price != null && (
        <span style={{ color: 'var(--pentad-muted)' }}>收盘 {fmtNum(item.price, 3)}</span>
      )}
    </div>
  );
}

function PlanSummary({ plan, live = false }: { plan: StrategyPlan; live?: boolean }) {
  const buys = plan.buy;
  const sells = plan.sell;
  const trims = plan.trim ?? [];
  const noMoves = buys.length === 0 && sells.length === 0 && trims.length === 0;
  const nextBasket = [
    ...plan.hold.map((item) => ({ item, change: '持有' })),
    ...trims.map((item) => ({
      item,
      change: item.prev_weight != null ? `减仓自 ${planWeightText(item.prev_weight)}` : '减仓',
    })),
    ...plan.buy.map((item) => ({ item, change: '新买入' })),
  ];
  return (
    <Space direction="vertical" size={2} style={{ width: '100%', marginTop: 4 }}>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        {live ? '盘中计划' : '节点动作'}
        {live ? '（收盘确认）' : ''}：买 {buys.length} · 卖 {sells.length}
        {trims.length > 0 ? ` · 减仓 ${trims.length}` : ''} · 持有 {plan.hold.length}
        {noMoves ? ' · 无买卖' : ''}
      </Typography.Text>
      {sells.map((item) => (
        <PlanMoveRow key={`sell-${item.code}`} item={item} action="sell" />
      ))}
      {trims.map((item) => (
        <PlanMoveRow key={`trim-${item.code}`} item={item} action="trim" />
      ))}
      {buys.map((item) => (
        <PlanMoveRow key={`buy-${item.code}`} item={item} action="buy" />
      ))}
      {nextBasket.length > 0 && (
        <div style={{ marginTop: 2 }}>
          <Typography.Text type="secondary" style={{ fontSize: 11 }}>
            换仓后持仓（{plan.effective_date ? `${plan.effective_date} 开盘生效` : '下一交易日开盘生效'}）：
          </Typography.Text>
          {nextBasket.map(({ item, change }) => (
            <div
              key={`next-${item.code}`}
              style={{ display: 'flex', gap: 6, fontSize: 11, lineHeight: '20px', flexWrap: 'wrap' }}
            >
              <span>
                {item.code} {item.name ?? ''}
              </span>
              <span style={{ color: 'var(--pentad-muted)' }}>
                {item.weight != null ? planWeightText(item.weight) : ''}
              </span>
              <span style={{ color: 'var(--pentad-muted)' }}>{change}</span>
            </div>
          ))}
        </div>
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
    return <Tag color="gold">节点 {plan?.node_date ?? strategy.action?.next_node ?? '—'} · 收盘已换仓</Tag>;
  }
  if (code === 'defense_trigger_pending') return <Tag color="orange">待触发</Tag>;
  if (code === 'defense_locked') return <Tag color="orange">锁定中</Tag>;
  if (code === 'defense_recover_pending') return <Tag color="blue">待恢复</Tag>;
  if (code === 'cash' || strategy.state.state === 'cash') return <Tag>现金 100%</Tag>;
  if (plan?.pending) return <Tag color="gold">节点 {plan.node_date} · 收盘已换仓</Tag>;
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
  const effective = plan?.effective_date ? `${plan.effective_date} 开盘生效` : '下一交易日开盘生效';
  const planLabel = plan
    ? plan.pending
      ? `最近节点 ${plan.node_date} · 收盘换仓 · ${effective}`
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
            下一步：
            {plan?.pending && plan.effective_date
              ? `${plan.effective_date} 开盘按新持仓运行`
              : (strategy.action?.label ?? `持有至下一节点 ${nextNode ?? '—'}`)}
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
        节点在决策日收盘同时完成买卖，新持仓下一交易日开盘生效；账本日度状态会在下一结算日切换，不代表订单未成交。盘中计划仅为预估，收盘确认。
      </Typography.Text>
    </Card>
  );
}
