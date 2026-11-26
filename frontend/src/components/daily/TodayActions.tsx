import { Card, Col, Row, Space, Tag, Typography } from 'antd';
import type { ReactNode } from 'react';
import type {
  DailyLive,
  LiveCoreActions,
  StrategyEntityToday,
  StrategyIdKey,
  StrategyOverview,
  StrategyPlanItem,
} from '../../api/types';
import { fmtPct } from '../common/format';

const META: Record<StrategyIdKey, { label: string; color: string }> = {
  core: { label: '原始策略', color: 'red' },
  gated: { label: '年线限制', color: 'blue' },
  defense: { label: '策略+防御', color: 'orange' },
};

function stateTag(strategy: StrategyEntityToday) {
  if (strategy.state.state === 'cash') return <Tag color="red">空仓</Tag>;
  if (strategy.state.state === 'defense') return <Tag color="orange">防御中</Tag>;
  return <Tag color="green">正常</Tag>;
}

function ActionTags({ label, color, items }: { label: string; color: string; items: StrategyPlanItem[] }) {
  if (items.length === 0) return null;
  return (
    <div style={{ marginTop: 6 }}>
      <Typography.Text type="secondary" style={{ fontSize: 11 }}>{label}</Typography.Text>
      <Space size={[4, 4]} wrap style={{ marginTop: 4 }}>
        {items.map((item) => (
          <Tag key={`${label}-${item.code}`} color={color}>
            {item.code}
            {item.name ? ` ${item.name}` : ''}
            {item.weight != null ? ` ${fmtPct(item.weight, 0)}` : ''}
          </Tag>
        ))}
      </Space>
    </div>
  );
}

function PlanLists({ hold, buy, sell }: { hold: StrategyPlanItem[]; buy: StrategyPlanItem[]; sell: StrategyPlanItem[] }) {
  const empty = hold.length === 0 && buy.length === 0 && sell.length === 0;
  return (
    <Space direction="vertical" size={0} style={{ width: '100%' }}>
      <ActionTags label="持有" color="blue" items={hold} />
      <ActionTags label="买入" color="red" items={buy} />
      <ActionTags label="卖出" color="green" items={sell} />
      {empty && <Typography.Text type="secondary" style={{ fontSize: 12 }}>无调仓动作</Typography.Text>}
    </Space>
  );
}

function StrategyAction({
  id,
  strategy,
  live,
  nextNode,
}: {
  id: StrategyIdKey;
  strategy: StrategyEntityToday;
  live?: DailyLive | null;
  nextNode?: string | null;
}) {
  const meta = META[id];
  const plan = strategy.plan ?? null;
  const liveActions: LiveCoreActions | null =
    id === 'core' && live?.live && live.actions && live.rebalance && plan?.node_date !== live.signal_date
      ? live.actions
      : null;
  const lists = liveActions ?? plan;
  const executed = Boolean(!liveActions && plan && !plan.pending);
  const planMoves = Boolean(plan && (plan.buy.length > 0 || plan.sell.length > 0));

  let status: ReactNode;
  if (liveActions) {
    status = <Tag color="processing">盘中预估 · 收盘确认</Tag>;
  } else if (plan?.pending) {
    status = planMoves
      ? <Tag color="gold">节点 {plan.node_date} · 待执行</Tag>
      : <Tag>节点 {plan.node_date} · 无调仓</Tag>;
  } else if (executed) {
    status = <Tag color="green">节点 {plan?.node_date} · 已执行</Tag>;
  } else if (strategy.state.state === 'cash') {
    status = <Tag>现金 100% · 无操作</Tag>;
  } else if (strategy.state.state === 'defense') {
    status = <Tag color="orange">防御锁定 · 无操作</Tag>;
  } else {
    status = <Tag>无调仓动作</Tag>;
  }

  return (
    <div>
      <Space size={6} wrap style={{ marginBottom: 4 }}>
        <Tag color={meta.color}>{meta.label}</Tag>
        {stateTag(strategy)}
        {status}
      </Space>
      {executed ? (
        <Typography.Text type="secondary" style={{ fontSize: 12, display: 'block', marginTop: 4 }}>
          本次节点已执行；今日无操作。{nextNode ? `下一节点 ${nextNode}。` : ''}
        </Typography.Text>
      ) : lists ? (
        <PlanLists hold={lists.hold} buy={lists.buy} sell={lists.sell} />
      ) : (
        <Typography.Text type="secondary" style={{ fontSize: 12, display: 'block', marginTop: 4 }}>
          {strategy.state.state === 'cash'
            ? '当前全部现金，等待年线回到 MA250 上方。'
            : strategy.state.state === 'defense'
              ? '防御篮子锁定至下一节点复核。'
              : '当前无需调仓。'}
        </Typography.Text>
      )}
      {liveActions && (
        <Typography.Text type="secondary" style={{ fontSize: 11, display: 'block', marginTop: 6 }}>
          {liveActions.note}
        </Typography.Text>
      )}
      {!liveActions && plan?.pending && (
        <Typography.Text type="secondary" style={{ fontSize: 11, display: 'block', marginTop: 6 }}>
          {planMoves
            ? '节点已决策，日度账本尚未推进；请核对实际成交。'
            : '节点已决策，持仓不变；账本推进后自动更新。'}
        </Typography.Text>
      )}
    </div>
  );
}

/** 今日操作：把最近节点/盘中预估的持有、买入、卖出直接写在今日页上。 */
export default function TodayActions({
  overview,
  live,
}: {
  overview: StrategyOverview;
  live?: DailyLive | null;
}) {
  const order: StrategyIdKey[] = ['core', 'defense'];
  const liveNode =
    live?.live && live.rebalance && live.actions?.mode === 'rebalance' && overview.strategies.core.plan?.node_date !== live.signal_date
      ? live.signal_date
      : null;
  return (
    <Card
      size="small"
      title="今日操作"
      extra={
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {liveNode
            ? `盘中节点 ${liveNode} · 以收盘为准`
            : `最近节点 ${overview.latest_node ?? '—'} · 下一节点 ${overview.next_node ?? '—'}`}
        </Typography.Text>
      }
    >
      <Row gutter={[16, 12]}>
        {order.map((id) => (
          <Col xs={24} lg={12} key={id}>
            <StrategyAction
              id={id}
              strategy={overview.strategies[id]}
              live={live}
              nextNode={overview.next_node}
            />
          </Col>
        ))}
      </Row>
      <Typography.Text type="secondary" style={{ fontSize: 11, display: 'block', marginTop: 10 }}>
        持有/买入/卖出来自后端节点账本；盘中只做预估，最终以收盘节点为准。
      </Typography.Text>
    </Card>
  );
}
