import { Alert, Button, Card, Popconfirm, Progress, Space, Table, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, useState } from 'react';
import type { DailyNodeRow, StrategyEntityEvent, StrategyEntityNode, StrategyHolding } from '../../api/types';
import { useDailyCoreStatus, useDailyNode, useDailyNodes, useRebuildDailyCore, useStrategyEvents, useStrategyNodes } from '../../hooks/useDailyPick';
import { fmtSignedPct, returnColor } from '../common/format';
import StrategyNodeDetail, { type StrategyKey } from './StrategyNodeDetail';

const REBALANCE_EVERY = 5;

/** 展开行内的节点明细: 独立组件持有 hooks, 只在该节点展开时挂载与请求。 */
interface StrategyNodeView {
  date: string;
  gate: boolean;
  risk: boolean;
  defense_active: boolean;
  trigger: string | null;
  core: StrategyHolding[];
  gated: StrategyHolding[];
  defense: StrategyHolding[];
  defense_return: number | null;
  return: number | null;
  return_end: string | null;
}

interface NodeRowView {
  key: string;
  kind: 'node' | 'event';
  signal_date: string;
  next_rebalance: string | null;
  generated_at: string | null;
  rule_version: string;
  scored: number;
  holdings: DailyNodeRow['holdings'];
  counts: DailyNodeRow['counts'];
  return: number | null;
  top10_return: number | null;
  hs300_return: number | null;
  event?: StrategyEntityEvent;
  eventHoldings?: StrategyHolding[];
}

function toHolding(h: StrategyEntityNode['holdings'][number]): StrategyHolding {
  return {
    code: h.code,
    name: h.name,
    weight: h.weight,
    entry_date: h.entry_date ?? '',
    down_capture: h.down_capture ?? undefined,
    down_excess: h.down_excess ?? undefined,
    beta: h.beta ?? undefined,
    vol: h.vol ?? undefined,
    dd120: h.dd120 ?? undefined,
    amount_yi: h.amount_yi ?? undefined,
    score: h.score ?? undefined,
  };
}

function NodeRowDetail({ signalDate, strategy, node }: { signalDate: string; strategy: StrategyKey; node: StrategyNodeView | undefined }) {
  const detail = useDailyNode(signalDate);
  return (
    <StrategyNodeDetail
      strategy={strategy}
      node={node}
      detail={detail.data}
      loading={detail.isLoading}
      error={detail.error}
    />
  );
}

/** 换仓节点: 每次换仓的完整交易计划(买/继续持有/卖), 默认就地展开最新节点。 */
export default function NodePanel({ strategy }: { strategy: StrategyKey }) {
  const nodes = useDailyNodes();
  // undefined = 尚未手动操作, 默认展开最新节点; null = 用户主动全部收起
  const coreNodes = useStrategyNodes('core');
  const gatedNodes = useStrategyNodes('gated');
  const defenseNodes = useStrategyNodes('defense');
  const events = useStrategyEvents(strategy);
  const nodeMap = useMemo(() => {
    const gated = new Map((gatedNodes.data?.nodes ?? []).map((n) => [n.signal_date, n]));
    const defense = new Map((defenseNodes.data?.nodes ?? []).map((n) => [n.signal_date, n]));
    const map = new Map<string, StrategyNodeView>();
    for (const core of coreNodes.data?.nodes ?? []) {
      const g = gated.get(core.signal_date);
      const d = defense.get(core.signal_date);
      const isDefense = d?.state?.state === 'defense';
      map.set(core.signal_date, {
        date: core.signal_date,
        gate: g?.state?.state !== 'cash',
        risk: isDefense,
        defense_active: isDefense,
        trigger: d?.state?.reason ?? null,
        core: core.holdings.map(toHolding),
        gated: (g?.holdings ?? []).map(toHolding),
        defense: (d?.holdings ?? []).map(toHolding),
        defense_return: d?.return ?? null,
        return: strategy === 'defense' ? d?.return ?? null : core.return,
        return_end: strategy === 'defense' ? d?.return_end ?? null : core.return_end ?? null,
      });
    }
    return map;
  }, [coreNodes.data, gatedNodes.data, defenseNodes.data, strategy]);
  const rows = useMemo<NodeRowView[]>(
    () => [...(nodes.data ?? [])].reverse().map((r) => ({ ...r, key: r.signal_date, kind: 'node' })),
    [nodes.data],
  );
  const eventChain = useMemo(() => {
    if (strategy !== 'defense') return [];
    return [...(events.data?.events ?? [])]
      .filter((e) => e.event_type === 'defense_trigger' || e.event_type === 'defense_recover')
      .slice(-6)
      .map((e) => ({
        ...e,
        action: e.event_type === 'defense_trigger' ? '卖原始 / 买防御' : '卖防御 / 买原始',
        holdings: (e.event_type === 'defense_trigger' ? nodeMap.get(e.node_date ?? '')?.defense : nodeMap.get(e.node_date ?? '')?.core) ?? [],
      }));
  }, [events.data, nodeMap, strategy]);
  const [picked, setPicked] = useState<string | null | undefined>(undefined);
  const expanded = picked === undefined ? (rows[0]?.signal_date ?? null) : picked;
  const toggle = (date: string) => setPicked(date === expanded ? null : date);

  const status = useDailyCoreStatus();
  const rebuild = useRebuildDailyCore();
  const queryClient = useQueryClient();
  const running = status.data?.state === 'running';
  const wasRunning = useRef(false);

  useEffect(() => {
    if (wasRunning.current && !running && status.data?.state === 'done') {
      queryClient.invalidateQueries({ queryKey: ['daily', 'core'] });
      queryClient.invalidateQueries({ queryKey: ['daily', 'nodes'] });
      queryClient.invalidateQueries({ queryKey: ['daily', 'node'] });
    }
    wasRunning.current = running;
  }, [running, status.data?.state, queryClient]);

  const columns: ColumnsType<NodeRowView> = [
    {
      title: '换仓日',
      dataIndex: 'signal_date',
      width: 120,
      fixed: 'left',
      render: (date: string) => <Typography.Text strong>{date}</Typography.Text>,
    },
    { title: '下次换仓', dataIndex: 'next_rebalance', width: 110, render: (v: string | null) => v ?? '—' },
    {
      title: '策略状态',
      width: 116,
      render: (_, row) => {
        if (row.kind === 'event') return <Tag color="orange">防御触发</Tag>;
        const node = nodeMap.get(row.signal_date);
        if (strategy === 'gated') {
          if (!node) return <Tag>—</Tag>;
          return node.gate ? <Tag color="green">执行</Tag> : <Tag color="red">空仓</Tag>;
        }
        if (strategy === 'defense') {
          if (!node) return <Tag>—</Tag>;
          return node.defense_active ? <Tag color="orange">防御</Tag> : <Tag color="green">正常</Tag>;
        }
        return <Tag color="blue">原始</Tag>;
      },
    },
    {
      title: '策略持仓',
      dataIndex: 'holdings',
      render: (items: DailyNodeRow['holdings'], row) => {
        if (row.kind === 'event') {
          return (
            <Space size={[4, 4]} wrap>
              {(row.eventHoldings ?? []).map((h) => (
                <Tag key={h.code} color={h.code === '511010' ? 'default' : 'orange'}>
                  {h.code} {h.name ?? ''} · {(h.weight * 100).toFixed(1)}%
                </Tag>
              ))}
            </Space>
          );
        }
        const node = nodeMap.get(row.signal_date);
        if (strategy === 'gated' && node && !node.gate) {
          return <Tag color="red">空仓 / 现金 100%</Tag>;
        }
        if (strategy === 'defense' && node?.defense_active) {
          return (
            <Space size={[4, 4]} wrap>
              {node.defense.map((h) => (
                <Tag key={h.code} color={h.code === '511010' ? 'default' : 'orange'}>
                  {h.code} {h.name ?? ''} · {(h.weight * 100).toFixed(1)}%
                </Tag>
              ))}
            </Space>
          );
        }
        return (
          <Typography.Text style={{ fontSize: 12 }}>
            {items.map((p) => `${p.code}${p.name ? ` ${p.name}` : ''}`).join(' · ')}
          </Typography.Text>
        );
      },
    },
    {
      title: '动作',
      width: 200,
      render: (_, row) => {
        if (row.kind === 'event') return <Tag color="orange">防御触发</Tag>;
        const node = nodeMap.get(row.signal_date);
        if (strategy === 'gated' && node && !node.gate) return <Tag>不交易</Tag>;
        if (strategy === 'defense' && node?.defense_active) return <Tag color="orange">防御篮子</Tag>;
        return (
          <Space size={4} wrap>
            <Tag color="red">买 {row.counts.buy}</Tag>
            <Tag color="blue">持 {row.counts.hold}</Tag>
            <Tag>卖 {row.counts.sell}</Tag>
          </Space>
        );
      },
    },
    {
      title: '策略节点收益',
      dataIndex: 'return',
      width: 112,
      align: 'right',
      render: (v: number | null, row) => {
        if (row.kind === 'event') return <span style={{ color: '#8c8c8c' }}>—</span>;
        const node = nodeMap.get(row.signal_date);
        let value = v;
        if (node) value = node.return;
        if (strategy === 'gated' && node && !node.gate) value = 0;
        return (
          <div>
            <span style={{ color: returnColor(value) }}>{fmtSignedPct(value)}</span>
            {node?.return_end && <div style={{ color: '#8c8c8c', fontSize: 10 }}>至 {node.return_end}</div>}
          </div>
        );
      },
    },
    {
      title: '前10等权(原始)',
      dataIndex: 'top10_return',
      width: 100,
      align: 'right',
      render: (v: number | null) => <span style={{ color: returnColor(v) }}>{fmtSignedPct(v)}</span>,
    },
    {
      title: '沪深300',
      dataIndex: 'hs300_return',
      width: 100,
      align: 'right',
      render: (v: number | null) => <span style={{ color: returnColor(v) }}>{fmtSignedPct(v)}</span>,
    },
    { title: '评分池', dataIndex: 'scored', width: 84, align: 'right', render: (v: number, row) => (row.kind === 'event' ? '—' : v) },
  ];

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card
        size="small"
        title={`换仓节点 / 周中触发 · 每 ${REBALANCE_EVERY} 个交易日一次`}
        extra={
          <Space size={8} wrap>
            <Typography.Text type="secondary">共 {nodes.data?.length ?? 0} 个节点 · {(events.data?.events ?? []).filter((e) => e.event_type === 'defense_trigger' || e.event_type === 'defense_recover').length} 个周中事件</Typography.Text>
            <Popconfirm
              title="回填全部换仓节点？"
              description="从 2015-01-05 锚点起每 5 个交易日推演一次，历史越长耗时越久（约 5 分钟）。"
              onConfirm={() => rebuild.mutate()}
              disabled={running}
            >
              <Button size="small" loading={rebuild.isPending || running} disabled={running}>
                {running ? '回填中' : '回填节点'}
              </Button>
            </Popconfirm>
          </Space>
        }
      >
        <Space direction="vertical" size={8} style={{ width: '100%' }}>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            每个节点就是一次完整交易计划：本次买入谁、谁继续持有、谁被卖出。节点之间持仓不变，
            所以「持有中」的日子没有新记录；节点收益按混合执行价结算：周四收盘卖、周五开盘买与顺延卖，
            其余按节点收盘，等权、不扣费用。「前10等权」是同一节点评分前 10 名持有到下一节点的收盘收益，
            「沪深300」是同区间指数涨跌，两者都不含成本，用来对照集中到 5 只划不划算、涨跌里有多少是市场给的。
            点任意节点行就地展开该节点明细，同一时间只展开一个。
          </Typography.Text>
          {running && (
            <Progress
              status="active"
              percent={status.data?.total ? Math.floor(((status.data.done ?? 0) / status.data.total) * 100) : 0}
              format={() => `${status.data?.done ?? 0}/${status.data?.total ?? 0}`}
            />
          )}
          {running && <Typography.Text type="secondary">{status.data?.msg}</Typography.Text>}
          {status.data?.state === 'failed' && <Alert type="error" showIcon message={status.data.error} />}
          {strategy !== 'core' && (events.data?.events.length ?? 0) > 0 && (
            <Card size="small" title="最近策略事件（含周中触发）">
              {strategy === 'defense' && (() => {
                const trigger = [...(events.data?.events ?? [])].reverse().find((e) => e.event_type === 'defense_trigger');
                return trigger ? (
                  <Alert
                    style={{ marginBottom: 8 }}
                    type="warning"
                    showIcon
                    message={`周中触发样例：${trigger.event_date}（非 5 日节点）`}
                    description="收盘确认 breadth60<30% 且沪深300<MA250 后，当天收盘卖出原始策略、买入防御篮子；本周锁定，直到下一个调仓节点再判断恢复。交易记录里已有这条卖出/买入。"
                  />
                ) : null;
              })()}
              <Space size={[6, 6]} wrap>
                {events.data?.events.slice(-12).map((e) => (
                  <Tag key={`${e.event_date}-${e.event_type}`} color={e.event_type.includes('trigger') ? 'orange' : e.event_type.includes('recover') ? 'blue' : 'default'}>
                    {e.event_date} {e.event_type === 'defense_trigger' ? '防御触发 · 卖原始/买防御' : e.event_type === 'defense_recover' ? '防御恢复 · 回原始' : e.event_type === 'gate_cash' ? '切换空仓' : e.event_type === 'gate_reopen' ? '恢复开仓' : e.event_type}
                  </Tag>
                ))}
              </Space>
            </Card>
          )}
          {eventChain.length > 0 && (
            <Card size="small" title="执行链路（周中触发单列）">
              <Space direction="vertical" size={6} style={{ width: '100%' }}>
                {eventChain.map((e) => (
                  <Space key={`${e.event_date}-${e.event_type}`} size={8} wrap>
                    <Tag color={e.event_type === 'defense_trigger' ? 'orange' : 'blue'}>{e.event_date}</Tag>
                    <Typography.Text strong>{e.event_type === 'defense_trigger' ? '防御触发' : '防御恢复'}</Typography.Text>
                    <Typography.Text type="secondary">{e.action}</Typography.Text>
                    <Space size={[4, 4]} wrap>
                      {e.holdings.map((h) => <Tag key={h.code}>{h.code} {h.name ?? ''} · {(h.weight * 100).toFixed(1)}%</Tag>)}
                    </Space>
                    {e.return != null && (
                      <Typography.Text style={{ color: returnColor(e.return) }}>
                        {(e.return * 100).toFixed(2)}% 至 {e.return_end}
                      </Typography.Text>
                    )}
                  </Space>
                ))}
              </Space>
              <Typography.Text type="secondary" style={{ fontSize: 12, display: 'block', marginTop: 8 }}>
                节点表按日期倒序；“防御触发”不在 5 日节点上，单列在这里，不参与节点收益计算。
              </Typography.Text>
            </Card>
          )}
          {nodes.error ? (
            <Alert type="error" showIcon message="节点列表加载失败" description={String(nodes.error)} />
          ) : (
            <Table<NodeRowView>
              size="small"
              rowKey="key"
              columns={columns}
              dataSource={rows}
              loading={nodes.isLoading}
              scroll={{ x: 1260 }}
              sticky
              pagination={{ defaultPageSize: 20, showSizeChanger: true, pageSizeOptions: [20, 50, 100] }}
              rowClassName={(row) => (row.signal_date === expanded ? 'daily-row-active' : '')}
              onRow={(row) => ({ onClick: () => row.kind === 'node' ? toggle(row.signal_date) : undefined, style: { cursor: row.kind === 'node' ? 'pointer' : 'default' } })}
              expandable={{
                expandedRowKeys: expanded ? [expanded] : [],
                onExpand: (isOpen, row) => setPicked(isOpen ? row.signal_date : null),
                rowExpandable: (row) => row.kind === 'node',
                expandedRowRender: (row) => <NodeRowDetail signalDate={row.signal_date} strategy={strategy} node={nodeMap.get(row.signal_date)} />,
              }}
            />
          )}
        </Space>
      </Card>

    </Space>
  );
}
