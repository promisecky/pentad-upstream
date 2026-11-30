import { Alert, Button, Card, Popconfirm, Progress, Segmented, Space, Table, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, useState } from 'react';
import type { DailyNodeRow, StrategyEntityEvent, StrategyEntityNode, StrategyHolding } from '../../api/types';
import { useDailyCoreStatus, useDailyNode, useDailyNodes, useRebuildDailyCore, useStrategyEvents, useStrategyNodes } from '../../hooks/useDailyPick';
import { fmtSignedPct, returnColor } from '../common/format';
import StrategyNodeDetail, { type StrategyKey } from './StrategyNodeDetail';
import EventDetailCard from './EventDetailCard';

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
  top10_return: number | null;
  hs300_return: number | null;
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
        top10_return: strategy === 'defense' ? d?.top10_return ?? null : core.top10_return ?? null,
        hs300_return: strategy === 'defense' ? d?.hs300_return ?? null : core.hs300_return ?? null,
      });
    }
    return map;
  }, [coreNodes.data, gatedNodes.data, defenseNodes.data, strategy]);
  const [sortAsc, setSortAsc] = useState(false);
  const rows = useMemo<NodeRowView[]>(() => {
    const base: NodeRowView[] = [...(nodes.data ?? [])].reverse().map((r) => ({ ...r, key: r.signal_date, kind: 'node' }));
    const nodeDates = new Set(base.map((r) => r.signal_date));
    const eventRows: NodeRowView[] = (events.data?.events ?? [])
      .filter((e) => e.event_type === 'defense_trigger' && !nodeDates.has(e.event_date))
      .map((e) => {
        const nextNode = nodeMap.get(e.node_date ?? '');
        return {
          key: e.event_date,
          kind: 'event',
          signal_date: e.event_date,
          next_rebalance: e.return_end ?? e.node_date ?? null,
          generated_at: null,
          rule_version: '—',
          scored: 0,
          holdings: [],
          counts: { hold: 0, buy: 0, sell: 0 },
          return: e.return ?? null,
          top10_return: e.top10_return ?? null,
          hs300_return: e.hs300_return ?? null,
          event: e,
          eventHoldings: nextNode?.defense ?? [],
        };
      });
    const combined = [...base, ...eventRows].sort((a, b) => b.signal_date.localeCompare(a.signal_date));
    return sortAsc ? combined.reverse() : combined;
  }, [nodes.data, events.data, nodeMap, sortAsc]);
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
      title: '类型',
      key: 'kind',
      width: 86,
      fixed: 'left',
      render: (_, row) => (row.kind === 'event' ? <Tag color="orange">周中触发</Tag> : <Tag>节点</Tag>),
    },
    {
      title: '开始日期',
      dataIndex: 'signal_date',
      width: 112,
      render: (date: string) => <Typography.Text strong>{date}</Typography.Text>,
    },
    {
      title: '结束日期',
      dataIndex: 'next_rebalance',
      width: 112,
      render: (v: string | null, row) => {
        const node = nodeMap.get(row.signal_date);
        return node?.return_end ?? v ?? '—';
      },
    },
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
      title: '段收益',
      dataIndex: 'return',
      width: 112,
      align: 'right',
      render: (v: number | null, row) => {
        const node = nodeMap.get(row.signal_date);
        let value = row.kind === 'event' ? v : node?.return ?? v;
        if (strategy === 'gated' && node && !node.gate) value = 0;
        const end = row.kind === 'event' ? row.event?.return_end : node?.return_end;
        return (
          <div>
            <span style={{ color: returnColor(value) }}>{fmtSignedPct(value)}</span>
            {end && <div style={{ color: 'var(--pentad-muted)', fontSize: 10 }}>至 {end}</div>}
          </div>
        );
      },
    },
    {
      title: '前10等权(原始)',
      dataIndex: 'top10_return',
      width: 100,
      align: 'right',
      render: (v: number | null, row) => {
        const node = row.kind === 'event' ? undefined : nodeMap.get(row.signal_date);
        const value = row.kind === 'event' ? row.top10_return : node?.top10_return ?? v;
        return <span style={{ color: returnColor(value) }}>{fmtSignedPct(value)}</span>;
      },
    },
    {
      title: '沪深300',
      dataIndex: 'hs300_return',
      width: 100,
      align: 'right',
      render: (v: number | null, row) => {
        const node = row.kind === 'event' ? undefined : nodeMap.get(row.signal_date);
        const value = row.kind === 'event' ? row.hs300_return : node?.hs300_return ?? v;
        return <span style={{ color: returnColor(value) }}>{fmtSignedPct(value)}</span>;
      },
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
            <Segmented size="small" value={sortAsc ? 'asc' : 'desc'} onChange={(v) => setSortAsc(v === 'asc')} options={[{ label: '最新在前', value: 'desc' }, { label: '时间正序', value: 'asc' }]} />
            <Typography.Text type="secondary">共 {nodes.data?.length ?? 0} 个节点 · {(events.data?.events ?? []).filter((e) => e.event_type === 'defense_trigger').length} 个周中触发</Typography.Text>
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
            所以「持有中」的日子没有新记录；节点收益按决策日收盘同时买卖结算，排名只使用 T-1 份额，
            等权、不扣费用。「前10等权」是同一节点评分前 10 名持有到下一节点的收盘收益，
            「沪深300」是同区间指数涨跌，两者都不含成本，用来对照集中到 5 只划不划算、涨跌里有多少是市场给的。
            点任意节点行就地展开该节点明细，同一时间只展开一个。
            表格按“开始日期 / 结束日期”展示；若周中触发防御，上一段会在触发日截断，下一行从触发日开始防御段。切“时间正序”可看完整链路。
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
              onRow={(row) => ({
                onClick: () => toggle(row.signal_date),
                style: { cursor: 'pointer', background: row.kind === 'event' ? 'var(--pentad-warning-bg)' : undefined },
              })}
              expandable={{
                expandedRowKeys: expanded ? [expanded] : [],
                onExpand: (isOpen, row) => setPicked(isOpen ? row.signal_date : null),
                rowExpandable: () => true,
                expandedRowRender: (row) =>
                  row.kind === 'event' && row.event ? (
                    <EventDetailCard event={row.event} holdings={row.eventHoldings ?? []} />
                  ) : (
                    <NodeRowDetail signalDate={row.signal_date} strategy={strategy} node={nodeMap.get(row.signal_date)} />
                  ),
              }}
            />
          )}
        </Space>
      </Card>

    </Space>
  );
}
