import { Alert, Card, Segmented, Space, Table, Tabs, Tag, Tooltip, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import type {
  DefenseCandidate,
  StrategyEntityEvent,
  StrategyEntityHolding,
  StrategyEntityNode,
  StrategyIdKey,
} from '../../api/types';
import { useDailyNode, useDefenseBasketAt, useStrategyEvents, useStrategyNodes } from '../../hooks/useDailyPick';
import { fmtNum, fmtPct, fmtSignedPct, returnColor } from '../common/format';
import { ActionTag } from './actionTag';
import EventDetailCard from './EventDetailCard';
import ExpandedKline from './ExpandedKline';
import LedgerTradesPanel from './LedgerTradesPanel';
import NodeDetailCard from './NodeDetailCard';
import { codeColumn, nameColumn } from './linkColumns';

type Filter = 'all' | StrategyIdKey;

const STRATEGY_LABEL: Record<StrategyIdKey, string> = {
  core: '原始',
  gated: '年线',
  defense: '防御',
};

const STRATEGY_COLOR: Record<StrategyIdKey, string> = {
  core: 'red',
  gated: 'blue',
  defense: 'orange',
};

interface TradeRow {
  key: string;
  kind: 'node' | 'event';
  strategy: StrategyIdKey;
  date: string;
  end: string | null;
  state: StrategyEntityNode['state'];
  node?: StrategyEntityNode;
  event?: StrategyEntityEvent;
  ongoing: boolean;
  holdings: StrategyEntityHolding[];
  counts?: { hold: number; buy: number; sell: number };
  value: number | null;
  navStart?: number | null;
  navEnd?: number | null;
  top10: number | null;
  hs300: number | null;
  returnEnd: string | null;
}

function CoreNodeDetail({ signalDate, segmentEnd }: { signalDate: string; segmentEnd: string | null }) {
  const detail = useDailyNode(signalDate);
  return <NodeDetailCard detail={detail.data} loading={detail.isLoading} error={detail.error} segmentEnd={segmentEnd} />;
}

function CashDetail() {
  return (
    <Card size="small">
      <Typography.Text type="secondary">现金 100%，本段不持有 ETF，段收益记 0。</Typography.Text>
    </Card>
  );
}

const defenseColumns: ColumnsType<StrategyEntityHolding> = [
  codeColumn(84),
  nameColumn(160),
  {
    title: '排名',
    dataIndex: 'node_rank',
    width: 68,
    align: 'right',
    render: (v: number | null | undefined) =>
      v == null ? '—' : <Tag color={v <= 3 ? 'gold' : 'default'}>{v}</Tag>,
  },
  { title: '权重', dataIndex: 'weight', width: 86, align: 'right', render: (v: number) => `${(v * 100).toFixed(2)}%` },
  { title: '防御分', dataIndex: 'score', width: 80, align: 'right', render: (v: number | null | undefined) => fmtNum(v, 3) },
  {
    title: 'MA60',
    dataIndex: 'ma60_ok',
    width: 72,
    render: (v: boolean | null | undefined, row) =>
      row.code === '511010' ? '—' : v == null ? '—' : v ? <Tag color="green">水上</Tag> : <Tag color="red">水下</Tag>,
  },
  { title: 'Beta', dataIndex: 'beta', width: 68, align: 'right', render: (v: number | null | undefined) => fmtNum(v, 2) },
  { title: '60日波动', dataIndex: 'vol', width: 84, align: 'right', render: (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(1)}%`) },
  { title: '最大相关', dataIndex: 'corr_max', width: 84, align: 'right', render: (v: number | null | undefined) => fmtNum(v, 2) },
  {
    title: '买入',
    width: 112,
    align: 'right',
    render: (_, row) => (
      <div>
        <div>{fmtNum(row.entry_price, 3)}</div>
        <div style={{ fontSize: 11, color: 'var(--pentad-muted)' }}>{row.entry_date ?? '—'}</div>
      </div>
    ),
  },
  {
    title: '卖出',
    width: 112,
    align: 'right',
    render: (_, row) => (
      <div>
        <div>{fmtNum(row.exit_price, 3)}</div>
        <div style={{ fontSize: 11, color: 'var(--pentad-muted)' }}>{row.exit_date ?? '持有中'}</div>
      </div>
    ),
  },
  {
    title: '区间收益',
    dataIndex: 'node_return',
    width: 92,
    align: 'right',
    render: (v: number | null | undefined, row) => (
      <div>
        <div style={{ color: returnColor(v) }}>{v == null ? '—' : fmtSignedPct(v)}</div>
        {row.mark_date && <div style={{ fontSize: 10, color: 'var(--pentad-muted)' }}>至 {row.mark_date}</div>}
      </div>
    ),
  },
  {
    title: '动作',
    width: 100,
    render: (_, row) =>
      row.code === '511010' ? <Tag>现金底仓</Tag> : row.action ? <ActionTag action={row.action} /> : '—',
  },
];

const defenseCandidateColumns: ColumnsType<DefenseCandidate> = [
  { title: '排名', dataIndex: 'rank', width: 58, align: 'right' },
  { title: '代码', dataIndex: 'code', width: 82 },
  { title: '名称', dataIndex: 'name', width: 180, ellipsis: true, render: (v: string | null, row) => v ?? row.code },
  { title: '防御分', dataIndex: 'score', width: 80, align: 'right', render: (v: number) => fmtNum(v, 3) },
  { title: 'Beta', dataIndex: 'beta', width: 68, align: 'right', render: (v: number) => fmtNum(v, 2) },
  { title: '60日波动', dataIndex: 'vol', width: 84, align: 'right', render: (v: number) => `${(v * 100).toFixed(1)}%` },
  { title: '最大相关', dataIndex: 'corr_max', width: 84, align: 'right', render: (v: number) => fmtNum(v, 2) },
  {
    title: 'MA60',
    dataIndex: 'ma60_ok',
    width: 72,
    render: (v: boolean | undefined) => (v == null ? '—' : v ? <Tag color="green">水上</Tag> : <Tag color="red">水下</Tag>),
  },
  {
    title: '结果',
    dataIndex: 'status',
    width: 150,
    render: (v: string) => (
      <Tag color={v === '入选' ? 'green' : v === 'MA60 水下' ? 'red' : v.startsWith('相关性') ? 'orange' : 'default'}>
        {v}
      </Tag>
    ),
  },
];

function DefenseNodeDetail({ node }: { node: StrategyEntityNode }) {
  const [expanded, setExpanded] = useState<string | null>(null);
  const defense = node.state?.state === 'defense';
  const basket = useDefenseBasketAt(node.signal_date, defense);
  const data = basket.data;

  return (
    <Space direction="vertical" size={8} style={{ width: '100%' }}>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        {defense
          ? '防御期持仓：40% 动态权益 + 60% 国债。点持仓行展开该标的在触发段内的 K 线；下方候选表说明本次为什么这样筛。'
          : '防御正常：沿用核心持仓；候选筛选只在防御触发后生效。点持仓行展开 K 线。'}
      </Typography.Text>
      {defense && data && (
        <Space size={[6, 6]} wrap>
          <Tag color={data.risk ? 'red' : 'green'}>风险状态：{data.risk ? '防御中' : '正常'}</Tag>
          <Tag>
            breadth60 {fmtPct(data.breadth60, 1)} / {fmtPct(data.threshold, 1)}
          </Tag>
          <Tag>合格候选 {data.candidate_count}</Tag>
          <Tag>MA60 上方 {data.ma60_above ?? '—'}</Tag>
          <Tag color="orange">入选 {(data.picks ?? []).length} 只 + 国债</Tag>
          <Tag>
            权益 {fmtPct(data.equity_weight, 0)} / 国债 {fmtPct(1 - data.equity_weight, 0)}
          </Tag>
          <Tag>截面日 {data.as_of ?? node.signal_date}</Tag>
        </Space>
      )}
      {defense && basket.isLoading && (
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          正在按节点日重建防御候选…
        </Typography.Text>
      )}
      {defense && basket.error && (
        <Alert type="warning" showIcon message="防御候选明细加载失败，下方仍展示节点持仓" description={String(basket.error)} />
      )}
      <Table<StrategyEntityHolding>
        size="small"
        rowKey="code"
        columns={defenseColumns}
        dataSource={node.holdings}
        pagination={false}
        scroll={{ x: 1_300 }}
        onRow={(row) => ({
          onClick: () => setExpanded((cur) => (cur === row.code ? null : row.code)),
          style: { cursor: 'pointer' },
        })}
        expandable={{
          expandedRowKeys: expanded ? [expanded] : [],
          onExpand: (open, row) => setExpanded(open ? row.code : null),
          expandedRowRender: (row) => (
            <ExpandedKline
              code={row.code}
              nodeDate={node.signal_date}
              entryDate={row.entry_date ?? node.signal_date}
              exitDate={node.return_end ?? node.next_node ?? undefined}
            />
          ),
        }}
      />
      {defense && data && (
        <>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            防御候选 TOP 20 · 入选 {(data.picks ?? []).length} 只；蓝色行为最终入选，其余在“结果”列标出淘汰原因。
          </Typography.Text>
          <Table<DefenseCandidate>
            size="small"
            rowKey="code"
            columns={defenseCandidateColumns}
            dataSource={(data.ranking ?? []).slice(0, 20)}
            pagination={false}
            scroll={{ x: 1_080 }}
            rowClassName={(row) => (row.selected ? 'daily-row-active' : '')}
          />
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            筛选顺序：硬底线 → 防御分降序 → MA60 水下跳过 → 相关性 &gt; {data.corr_cap} 跳过 → 最多 top3 →
            inverse-vol 加权；防御期 {fmtPct(data.equity_weight, 0)} 动态权益 + {fmtPct(1 - data.equity_weight, 0)} 国债。
          </Typography.Text>
        </>
      )}
    </Space>
  );
}

function actionText(row: TradeRow): string {
  if (row.kind === 'event') return '卖原始 / 买防御';
  if (row.state?.state === 'cash') return row.counts?.sell ? `清仓 ${row.counts.sell}` : '不交易';
  if (row.state?.state === 'defense') {
    const c = row.counts;
    return c ? `防御调仓 买${c.buy} / 持${c.hold} / 卖${c.sell}` : '防御篮子';
  }
  const c = row.counts;
  return c ? `买 ${c.buy} / 持 ${c.hold} / 卖 ${c.sell}` : '—';
}

function typeTag(row: TradeRow) {
  if (row.kind === 'event') return <Tag color="orange">周中触发</Tag>;
  if (row.state?.state === 'cash') return <Tag color="red">年线空仓</Tag>;
  if (row.state?.state === 'defense') return <Tag color="orange">节点·防御</Tag>;
  return <Tag>节点</Tag>;
}

function stateTag(row: TradeRow) {
  if (row.kind === 'event') return <Tag color="orange">防御触发</Tag>;
  if (row.state?.state === 'cash') return <Tag color="red">空仓</Tag>;
  if (row.state?.state === 'defense') return <Tag color="orange">防御</Tag>;
  return <Tag color="green">正常</Tag>;
}

interface ComparisonRow {
  key: string;
  kind: 'node' | 'event';
  date: string;
  end: string | null;
  core?: TradeRow;
  gated?: TradeRow;
  defense?: TradeRow;
  event?: TradeRow;
  staleCore?: string;
  staleGated?: string;
  top10: number | null;
  hs300: number | null;
}

function latestNodeBefore(rows: TradeRow[], strategy: StrategyIdKey, date: string): TradeRow | undefined {
  return rows
    .filter((row) => row.kind === 'node' && row.strategy === strategy && row.date < date)
    .sort((a, b) => b.date.localeCompare(a.date))[0];
}

/** 一行一个节点/事件，三策略并排；避免同一天重复三行。 */
function buildComparisonRows(rows: TradeRow[]): ComparisonRow[] {
  const nodeGroups = new Map<string, Partial<Record<StrategyIdKey, TradeRow>>>();
  const events = new Map<string, TradeRow[]>();
  for (const row of rows) {
    if (row.kind === 'node') {
      const group = nodeGroups.get(row.date) ?? {};
      group[row.strategy] = row;
      nodeGroups.set(row.date, group);
    } else {
      events.set(row.date, [...(events.get(row.date) ?? []), row]);
    }
  }
  const dates = Array.from(new Set(rows.map((row) => row.date)));
  const out: ComparisonRow[] = [];
  for (const date of dates) {
    const group = nodeGroups.get(date);
    const dateEvents = events.get(date) ?? [];
    if (dateEvents.length > 0) {
      // 周中触发日不再另起一行：把同日 core/gated 的强换并入触发行，避免“未交易”误读。
      const core = group?.core ?? latestNodeBefore(rows, 'core', date);
      const gated = group?.gated ?? latestNodeBefore(rows, 'gated', date);
      const coreFresh = core?.date === date;
      const gatedFresh = gated?.date === date;
      for (const event of dateEvents) {
        out.push({
          key: event.key,
          kind: 'event',
          date,
          end: core?.end ?? event.end ?? event.event?.node_date ?? null,
          core,
          gated,
          defense: event,
          event,
          staleCore: coreFresh ? undefined : core?.date,
          staleGated: gatedFresh ? undefined : gated?.date,
          top10: coreFresh ? core.top10 : event.top10,
          hs300: coreFresh ? core.hs300 : event.hs300,
        });
      }
      continue;
    }
    if (group) {
      const core = group.core;
      const gated = group.gated;
      const defense = group.defense;
      out.push({
        key: `node-${date}`,
        kind: 'node',
        date,
        end: core?.end ?? gated?.end ?? defense?.end ?? null,
        core,
        gated,
        defense,
        top10: core?.top10 ?? gated?.top10 ?? defense?.top10 ?? null,
        hs300: core?.hs300 ?? gated?.hs300 ?? defense?.hs300 ?? null,
      });
    }
  }
  return out;
}

function StrategyCell({
  row,
  staleDate,
  hideReturn,
}: {
  row?: TradeRow;
  staleDate?: string;
  hideReturn?: boolean;
}) {
  if (!row) return <Typography.Text type="secondary">—</Typography.Text>;
  const state = row.state?.state;
  const isEvent = row.kind === 'event';
  const forced = !isEvent && row.node?.state?.decision_kind === 'defense_exclusion';
  const label = isEvent ? '防御触发' : forced ? '强换' : state === 'cash' ? '空仓' : state === 'defense' ? '防御' : '正常';
  const color = isEvent ? 'orange' : forced ? 'volcano' : state === 'cash' ? 'red' : state === 'defense' ? 'orange' : 'green';
  return (
    <Space direction="vertical" size={3} style={{ fontSize: 12 }}>
      <Space size={6} wrap>
        <Tag color={color} style={{ marginInlineEnd: 0 }}>{label}</Tag>
        {!hideReturn && <span style={{ color: returnColor(row.value) }}>{fmtSignedPct(row.value)}</span>}
        {staleDate && (
          <Typography.Text type="secondary" style={{ fontSize: 10 }}>
            沿用 {staleDate}
          </Typography.Text>
        )}
      </Space>
      {!hideReturn && row.navStart != null && row.navEnd != null && (
        <Typography.Text type="secondary" style={{ fontSize: 10 }}>
          净值 {fmtNum(row.navStart, 3)} → {fmtNum(row.navEnd, 3)}
        </Typography.Text>
      )}
      {row.holdings.length > 0 ? (
        <Space size={[3, 3]} wrap>
          {row.holdings.map((holding) => {
            const label = holding.name ? `${holding.name}（${holding.code}）` : holding.code;
            return (
              <Tooltip key={holding.code} title={`${label} · ${(holding.weight * 100).toFixed(1)}%`}>
                <Tag style={{ marginInlineEnd: 0, fontSize: 10, padding: "0 4px", lineHeight: "16px" }}>
                  {holding.name ?? holding.code} {(holding.weight * 100).toFixed(0)}%
                </Tag>
              </Tooltip>
            );
          })}
        </Space>
      ) : (
        <Typography.Text type="secondary" style={{ fontSize: 11 }}>现金 100%</Typography.Text>
      )}
      <Typography.Text type="secondary" style={{ fontSize: 10 }}>
        {hideReturn ? '未交易' : actionText(row)}
      </Typography.Text>
      {!hideReturn && row.returnEnd && (
        <Typography.Text type="secondary" style={{ fontSize: 10 }}>至 {row.returnEnd}</Typography.Text>
      )}
    </Space>
  );
}

function StrategyDetail({ strategy, row, staleDate }: { strategy: StrategyIdKey; row?: TradeRow; staleDate?: string }) {
  if (!row) return <Typography.Text type="secondary">该策略在这一行没有执行记录。</Typography.Text>;
  if (row.kind === 'event' && row.event) return <EventDetailCard event={row.event} holdings={row.holdings} />;
  if (strategy === 'gated' && row.state?.state === 'cash') return <CashDetail />;
  if (strategy === 'defense' && row.state?.state === 'defense' && row.node) {
    return <DefenseNodeDetail node={row.node} />;
  }
  if (row.node) {
    return (
      <Space direction="vertical" size={8} style={{ width: '100%' }}>
        {staleDate && (
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            周中触发时沿用 {staleDate} 节点持仓。
          </Typography.Text>
        )}
        {strategy === 'gated' && (
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            年线限制在 MA250 上方沿用原始策略，以下为同一节点的原始明细。
          </Typography.Text>
        )}
        {strategy === 'defense' && (
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            策略+防御当前正常，沿用原始策略，以下为同一节点的原始明细。
          </Typography.Text>
        )}
        <CoreNodeDetail signalDate={row.date} segmentEnd={row.returnEnd} />
      </Space>
    );
  }
  return <Typography.Text type="secondary">暂无明细</Typography.Text>;
}

const comparisonColumns: ColumnsType<ComparisonRow> = [
  {
    title: '类型',
    width: 86,
    fixed: 'left',
    render: (_, row) => (row.kind === 'event' ? <Tag color="orange">周中触发</Tag> : <Tag>节点</Tag>),
  },
  {
    title: '开始日期',
    dataIndex: 'date',
    width: 108,
    render: (v: string) => <Typography.Text strong>{v}</Typography.Text>,
  },
  {
    title: '结束日期',
    width: 108,
    render: (_, row) => row.end ?? (row.kind === 'event' ? '—' : '持有中'),
  },
  {
    title: '原始策略',
    width: 250,
    render: (_, row) => {
      const sameDay = row.core?.date === row.date;
      return (
        <StrategyCell
          row={row.core}
          staleDate={row.kind === 'event' && !sameDay ? row.staleCore : undefined}
          hideReturn={row.kind === 'event' && !sameDay}
        />
      );
    },
  },
  {
    title: '年线限制',
    width: 190,
    render: (_, row) => {
      const sameDay = row.gated?.date === row.date;
      return (
        <StrategyCell
          row={row.gated}
          staleDate={row.kind === 'event' && !sameDay ? row.staleGated : undefined}
          hideReturn={row.kind === 'event' && !sameDay}
        />
      );
    },
  },
  {
    title: '策略+防御',
    width: 260,
    render: (_, row) => <StrategyCell row={row.defense} />,
  },
  {
    title: '前10等权',
    width: 90,
    align: 'right',
    render: (_, row) => <span style={{ color: returnColor(row.top10) }}>{fmtSignedPct(row.top10)}</span>,
  },
  {
    title: '沪深300',
    width: 90,
    align: 'right',
    render: (_, row) => <span style={{ color: returnColor(row.hs300) }}>{fmtSignedPct(row.hs300)}</span>,
  },
];

/** 节点明细视图：保留原有节点对照、完整交易/持仓/K 线。 */
function TradesDetailPanel() {
  const [params, setParams] = useSearchParams();
  const value = params.get('strategy');
  const filter: Filter = value === 'core' || value === 'gated' || value === 'defense' ? value : 'all';
  const core = useStrategyNodes('core');
  const gated = useStrategyNodes('gated');
  const defense = useStrategyNodes('defense');
  const defenseEvents = useStrategyEvents('defense');
  const [asc, setAsc] = useState(false);

  const loading = core.isLoading || gated.isLoading || defense.isLoading;
  const error = core.error ?? gated.error ?? defense.error;

  const allRows = useMemo<TradeRow[]>(() => {
    const out: TradeRow[] = [];
    const byStrategy: Array<[StrategyIdKey, StrategyEntityNode[]]> = [
      ['core', core.data?.nodes ?? []],
      ['gated', gated.data?.nodes ?? []],
      ['defense', defense.data?.nodes ?? []],
    ];
    for (const [strategy, nodes] of byStrategy) {
      for (const node of nodes) {
        out.push({
          key: `${strategy}-${node.signal_date}`,
          kind: 'node',
          strategy,
          date: node.signal_date,
          end: node.return_end ?? node.next_node ?? null,
          state: node.state,
          node,
          ongoing: Boolean(node.ongoing),
          holdings: node.holdings,
          counts: node.counts,
          value: node.return,
          navStart: node.nav_start ?? null,
          navEnd: node.nav_end ?? null,
          top10: node.top10_return ?? null,
          hs300: node.hs300_return ?? null,
          returnEnd: node.return_end ?? null,
        });
      }
    }
    const defenseNodeDates = new Set((defense.data?.nodes ?? []).map((n) => n.signal_date));
    const defenseByDate = new Map((defense.data?.nodes ?? []).map((n) => [n.signal_date, n]));
    for (const event of defenseEvents.data?.events ?? []) {
      if (event.event_type !== 'defense_trigger' || defenseNodeDates.has(event.event_date)) continue;
      const nextNode = event.node_date ? defenseByDate.get(event.node_date) : undefined;
      out.push({
        key: `defense-${event.event_date}-${event.event_type}`,
        kind: 'event',
        strategy: 'defense',
        date: event.event_date,
        end: event.return_end ?? event.node_date ?? null,
        state: null,
        event,
        ongoing: false,
        holdings: nextNode?.holdings ?? [],
        value: event.return ?? null,
        navStart: event.nav_start ?? null,
        navEnd: event.nav_end ?? null,
        top10: event.top10_return ?? null,
        hs300: event.hs300_return ?? null,
        returnEnd: event.return_end ?? event.node_date ?? null,
      });
    }
    out.sort((a, b) => a.date.localeCompare(b.date));
    return asc ? out : out.reverse();
  }, [core.data, gated.data, defense.data, defenseEvents.data, asc]);

  const filteredRows = useMemo(
    () => (filter === 'all' ? allRows : allRows.filter((row) => row.strategy === filter)),
    [allRows, filter],
  );
  const comparisonRows = useMemo(() => buildComparisonRows(allRows), [allRows]);

  const setFilter = (next: Filter) => {
    setAsc(false);
    const nextParams = new URLSearchParams(params);
    if (next === 'all') nextParams.delete('strategy');
    else nextParams.set('strategy', next);
    setParams(nextParams, { replace: true });
  };

  const columns: ColumnsType<TradeRow> = [
    {
      title: '类型',
      width: 92,
      fixed: 'left',
      render: (_, row) => typeTag(row),
    },
    {
      title: '策略',
      width: 76,
      render: (_, row) => <Tag color={STRATEGY_COLOR[row.strategy]}>{STRATEGY_LABEL[row.strategy]}</Tag>,
    },
    { title: '开始日期', dataIndex: 'date', width: 108, render: (v: string) => <Typography.Text strong>{v}</Typography.Text> },
    {
      title: '结束日期',
      width: 108,
      render: (_, row) =>
        row.end ??
        (row.ongoing ? (row.state?.state === 'cash' ? '待下一节点' : '持有中') : '—'),
    },
    { title: '状态', width: 92, render: (_, row) => stateTag(row) },
    {
      title: '持仓',
      render: (_, row) => {
        if (row.holdings.length === 0) return <Tag color="default">现金 100%</Tag>;
        return (
          <Space size={[4, 4]} wrap>
            {row.holdings.map((h) => {
              const label = h.name ? `${h.name}（${h.code}）` : h.code;
              return (
                <Tooltip key={h.code} title={label}>
                  <Tag color={h.code === "511010" ? "default" : "blue"}>
                    {h.name ?? h.code} · {(h.weight * 100).toFixed(1)}%
                  </Tag>
                </Tooltip>
              );
            })}
          </Space>
        );
      },
    },
    { title: '动作', width: 190, render: (_, row) => <Typography.Text style={{ fontSize: 12 }}>{actionText(row)}</Typography.Text> },
    {
      title: '段收益',
      width: 108,
      align: 'right',
      render: (_, row) => (
        <div>
          <span style={{ color: returnColor(row.value) }}>{fmtSignedPct(row.value)}</span>
          {row.returnEnd && <div style={{ color: 'var(--pentad-muted)', fontSize: 10 }}>至 {row.returnEnd}</div>}
        </div>
      ),
    },
    {
      title: '前10等权',
      width: 96,
      align: 'right',
      render: (_, row) => <span style={{ color: returnColor(row.top10) }}>{fmtSignedPct(row.top10)}</span>,
    },
    {
      title: '沪深300',
      width: 96,
      align: 'right',
      render: (_, row) => <span style={{ color: returnColor(row.hs300) }}>{fmtSignedPct(row.hs300)}</span>,
    },
  ];

  if (error) {
    return <Alert type="error" showIcon message="交易记录加载失败" description={String(error)} />;
  }

  return (
    <Card
      size="small"
      title={
        <Space size={8} wrap>
          <span>交易记录</span>
          {filter === 'all' ? (
            <Tag color="blue">三策略对照</Tag>
          ) : (
            <Tag color={STRATEGY_COLOR[filter]}>{STRATEGY_LABEL[filter]}</Tag>
          )}
          <Tooltip title="节点收益：节点后新买入按成交日开盘、继续持有按节点收盘、等权、不扣费用；周中防御触发段从触发日收盘算到下一节点。">
            <Typography.Text type="secondary" style={{ fontSize: 12, cursor: 'help' }}>口径说明</Typography.Text>
          </Tooltip>
        </Space>
      }
      extra={
        <Space size={8} wrap>
          <Segmented
            size="small"
            value={filter}
            onChange={(v) => setFilter(v as Filter)}
            options={[
              { label: '全部', value: 'all' },
              { label: '原始', value: 'core' },
              { label: '年线', value: 'gated' },
              { label: '防御', value: 'defense' },
            ]}
          />
          <Segmented
            size="small"
            value={asc ? 'asc' : 'desc'}
            onChange={(v) => setAsc(v === 'asc')}
            options={[
              { label: '最新在前', value: 'desc' },
              { label: '时间正序', value: 'asc' },
            ]}
          />
        </Space>
      }
    >
      {filter === 'all' ? (
        <>
          <Table<ComparisonRow>
            size="small"
            rowKey="key"
            loading={loading}
            columns={comparisonColumns}
            dataSource={comparisonRows}
            scroll={{ x: 1180 }}
            sticky
            pagination={{ defaultPageSize: 20, showSizeChanger: true, pageSizeOptions: [20, 50, 100] }}
            locale={{ emptyText: '暂无交易记录' }}
            rowClassName={(row) => (row.kind === 'event' ? 'daily-row-active' : '')}
            expandable={{
              rowExpandable: () => true,
              expandRowByClick: true,
              expandedRowRender: (row) => (
                <Tabs
                  size="small"
                  defaultActiveKey={row.kind === 'event' ? 'defense' : 'core'}
                  items={[
                    {
                      key: 'core',
                      label: '原始',
                      children: <StrategyDetail strategy="core" row={row.core} staleDate={row.staleCore} />,
                    },
                    {
                      key: 'gated',
                      label: '年线',
                      children: <StrategyDetail strategy="gated" row={row.gated} staleDate={row.staleGated} />,
                    },
                    {
                      key: 'defense',
                      label: '策略+防御',
                      children: <StrategyDetail strategy="defense" row={row.defense} />,
                    },
                  ]}
                />
              ),
            }}
          />
          <Typography.Text type="secondary" style={{ fontSize: 11, display: 'block', marginTop: 8 }}>
            默认按日期对照三策略；切换上方策略筛选查看单策略完整动作、持仓 K 线与防御公式。周中触发行：原始/年线当日有强换时展示强换后的持仓与收益，无重叠时沿用上一节点。
          </Typography.Text>
        </>
      ) : (
        <Table<TradeRow>
          size="small"
          rowKey="key"
          loading={loading}
          columns={columns}
          dataSource={filteredRows}
          scroll={{ x: 1280 }}
          sticky
          pagination={{ defaultPageSize: 20, showSizeChanger: true, pageSizeOptions: [20, 50, 100] }}
          locale={{ emptyText: '该筛选下暂无交易记录' }}
          expandable={{
            rowExpandable: () => true,
            expandRowByClick: true,
            expandedRowRender: (row) => {
              if (row.kind === 'event' && row.event) {
                return <EventDetailCard event={row.event} holdings={row.holdings} />;
              }
              if (row.strategy === 'gated' && row.state?.state === 'cash') return <CashDetail />;
              if (row.strategy === 'defense' && row.state?.state === 'defense' && row.node) {
                return <DefenseNodeDetail node={row.node} />;
              }
              if (row.node) {
                return (
                  <Space direction="vertical" size={8} style={{ width: '100%' }}>
                    {row.strategy === 'gated' && (
                      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                        年线限制在 MA250 上方沿用原始策略，以下为同一节点的原始明细。
                      </Typography.Text>
                    )}
                    {row.strategy === 'defense' && row.state?.state !== 'defense' && (
                      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                        策略+防御当前正常，沿用原始策略，以下为同一节点的原始明细。
                      </Typography.Text>
                    )}
                    <CoreNodeDetail signalDate={row.date} segmentEnd={row.returnEnd} />
                  </Space>
                );
              }
              return <Typography.Text type="secondary">暂无明细</Typography.Text>;
            },
          }}
        />
      )}
    </Card>
  );
}

/** 交易记录：默认看日度账本的周/月汇总；需要逐节点执行/K 线时切到明细视图。 */
export default function TradesPanel() {
  const [params, setParams] = useSearchParams();
  const view = params.get('view') === 'detail' ? 'detail' : 'ledger';
  const setView = (next: 'ledger' | 'detail') => {
    const nextParams = new URLSearchParams(params);
    if (next === 'detail') nextParams.set('view', 'detail');
    else nextParams.delete('view');
    setParams(nextParams, { replace: true });
  };
  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      <Segmented
        size="small"
        value={view}
        onChange={(value) => setView(value as 'ledger' | 'detail')}
        options={[
          { label: '账本汇总', value: 'ledger' },
          { label: '执行明细', value: 'detail' },
        ]}
      />
      {view === 'ledger' ? <LedgerTradesPanel /> : <TradesDetailPanel />}
    </Space>
  );
}
