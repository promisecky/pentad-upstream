import { Alert, Button, Card, Col, Grid, Pagination, Row, Segmented, Space, Table, Tabs, Tag, Tooltip, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import type {
  StrategyHoldingPnl,
  StrategyIdKey,
  StrategyLedgerDay,
  StrategyLedgerSegment,
  StrategyLedgerTrade,
  StrategyPeriodCell,
} from '../../api/types';
import { useStrategyLedger, useStrategyLedgerSummary } from '../../hooks/useDailyPick';
import { fmtNum, fmtPct, fmtSignedPct, returnColor } from '../common/format';

type Filter = 'all' | StrategyIdKey;
type Range = '3y' | '5y' | 'all';

const STRATEGY_LABEL: Record<StrategyIdKey, string> = {
  core: '原始策略',
  gated: '年线限制',
  defense: '策略+防御',
};

const STRATEGY_COLOR: Record<StrategyIdKey, string> = {
  core: 'red',
  gated: 'blue',
  defense: 'orange',
};

function stateTag(state: string | null | undefined) {
  if (state === 'cash') return <Tag color="red">空仓</Tag>;
  if (state === 'defense') return <Tag color="orange">防御</Tag>;
  if (state === 'normal') return <Tag color="green">正常</Tag>;
  return <Tag>—</Tag>;
}

function HoldingList({
  rows,
  limit = 6,
  empty = '现金',
  pnlMap,
  showContribution = false,
}: {
  rows: Array<{ code: string; name?: string | null; weight: number }>;
  limit?: number;
  empty?: string;
  pnlMap?: Map<string, StrategyHoldingPnl>;
  showContribution?: boolean;
}) {
  if (!rows.length) return <Typography.Text type="secondary" style={{ fontSize: 12 }}>{empty}</Typography.Text>;
  return (
    <Space direction="vertical" size={1} style={{ width: '100%' }}>
      {rows.slice(0, limit).map((row) => {
        const pnl = pnlMap?.get(row.code);
        return (
          <div key={row.code} style={{ display: 'flex', gap: 4, alignItems: 'baseline', fontSize: 12, minWidth: 0 }}>
            <span style={{ fontFamily: 'monospace' }}>{row.code}</span>
            <Tooltip title={`${row.name ?? row.code} · ${fmtPct(row.weight, 1)}`}>
              <span style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                {row.name ?? '—'}
              </span>
            </Tooltip>
            <span style={{ color: '#8c8c8c', width: 32, textAlign: 'right' }}>{fmtPct(row.weight, 0)}</span>
            {pnl?.return != null && (
              <Tooltip
                title={`ETF区间 ${fmtSignedPct(pnl.return)} · 日均权重 ${fmtPct(pnl.weight, 1)} · 贡献（日权重×日涨跌）${fmtSignedPct(pnl.contribution)}`}
              >
                <span style={{ color: returnColor(pnl.return), width: 52, textAlign: 'right' }}>
                  {fmtSignedPct(pnl.return)}
                </span>
              </Tooltip>
            )}
            {showContribution && pnl?.contribution != null && (
              <span style={{ color: returnColor(pnl.contribution), width: 52, textAlign: 'right' }}>
                {fmtSignedPct(pnl.contribution)}
              </span>
            )}
          </div>
        );
      })}
      {rows.length > limit && (
        <Typography.Text type="secondary" style={{ fontSize: 11 }}>另有 {rows.length - limit} 只</Typography.Text>
      )}
    </Space>
  );
}

function pnlMapOf(cell: StrategyPeriodCell): Map<string, StrategyHoldingPnl> {
  return new Map(cell.holdings_pnl.map((row) => [row.code, row]));
}

function HoldingPnlList({ rows }: { rows: StrategyHoldingPnl[] }) {
  if (!rows.length) return <Typography.Text type="secondary" style={{ fontSize: 12 }}>本期没有持仓</Typography.Text>;
  const statusLabel: Record<StrategyHoldingPnl['status'], string> = {
    held: '持有中',
    bought: '本期买入',
    sold: '已卖出',
  };
  return (
    <Space direction="vertical" size={0} style={{ width: '100%' }}>
      {rows.map((row) => (
        <div key={row.code} style={{ borderTop: '1px solid #f0f0f0', padding: '5px 0', width: '100%' }}>
          <div style={{ display: 'flex', gap: 4, alignItems: 'center', minWidth: 0 }}>
            <span style={{ fontFamily: 'monospace', fontSize: 12 }}>{row.code}</span>
            <Tooltip title={row.name ?? row.code}>
              <span style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', fontSize: 12 }}>
                {row.name ?? '—'}
              </span>
            </Tooltip>
            <span style={{ color: returnColor(row.return), fontSize: 12 }}>{fmtSignedPct(row.return)}</span>
          </div>
          <div style={{ fontSize: 11, color: '#8c8c8c' }}>
            {statusLabel[row.status]} · 日均权重 {fmtPct(row.weight, 0)} · 持有 {row.days} 天 ·{' '}
            {row.start_date ?? '—'} → {row.end_date ?? '—'} · 贡献 {fmtSignedPct(row.contribution)}
          </div>
        </div>
      ))}
    </Space>
  );
}

function reasonLabel(reason?: string | null): string {
  if (!reason) return '—';
  if (reason === 'normal') return '正常调仓';
  if (reason === '5日节点') return '5日节点';
  if (reason.startsWith('defense_trigger=')) return `防御触发 ${reason.split('=')[1]}`;
  if (reason === 'defense_trigger') return '防御触发';
  if (reason.startsWith('defense_node=')) return '防御锁定 · 节点调仓';
  if (reason === 'defense_node') return '防御锁定 · 节点调仓';
  if (reason === 'defense_recover') return '恢复原始';
  if (reason === 'ma250_above') return '年线上方沿用原始';
  if (reason === 'ma250_below_cash') return '年线下方空仓';
  if (reason === '沿用原始') return '沿用原始';
  if (reason === '年线上方沿用原始') return '年线上方沿用原始';
  if (reason === '年线恢复开仓') return '年线恢复开仓';
  if (reason === '年线下方空仓') return '年线下方空仓';
  return reason;
}

function stateChangeText(change: StrategyPeriodCell['state_changes'][number]): string {
  const label = change.state === 'defense' ? '防御' : change.state === 'cash' ? '空仓' : '正常';
  if (change.reason === 'node_normal' || change.reason === 'defense_recover') return `${label}（恢复）`;
  if (change.reason?.startsWith('defense_trigger')) return `${label}（触发）`;
  if (change.state === 'cash' && change.reason?.includes('ma250')) return `${label}（年线下方）`;
  return label;
}

function TradesTable({ trades, compact = false }: { trades: StrategyLedgerTrade[]; compact?: boolean }) {
  const columns: ColumnsType<StrategyLedgerTrade> = [
    { title: '成交日', dataIndex: 'trade_date', width: 100 },
    {
      title: '标的',
      width: 150,
      render: (_, row) => (
        <div>
          <span>{row.code}</span>
          <div style={{ fontSize: 11, color: '#8c8c8c' }}>{row.name ?? '—'}</div>
        </div>
      ),
    },
    {
      title: '方向',
      dataIndex: 'action',
      width: 64,
      render: (v: 'buy' | 'sell') => <Tag color={v === 'buy' ? 'red' : 'green'}>{v === 'buy' ? '买' : '卖'}</Tag>,
    },
    {
      title: '时机',
      dataIndex: 'timing',
      width: 64,
      render: (v?: 'open' | 'close') => (v === 'close' ? '收盘' : '开盘'),
    },
    {
      title: '权重变化',
      dataIndex: 'delta_weight',
      width: 96,
      align: 'right',
      render: (v: number | null) => <span style={{ color: returnColor(v) }}>{fmtSignedPct(v)}</span>,
    },
    {
      title: '成交价',
      dataIndex: 'price',
      width: 84,
      align: 'right',
      render: (v: number | null) => fmtNum(v, 3),
    },
    ...(compact
      ? []
      : [{ title: '原因', dataIndex: 'reason', ellipsis: true, render: (v: string | null) => reasonLabel(v) }]),
  ];
  return (
    <Table<StrategyLedgerTrade>
      size="small"
      rowKey={(row) => `${row.trade_date}-${row.code}-${row.action}`}
      columns={columns}
      dataSource={trades}
      pagination={false}
      scroll={{ x: compact ? 560 : 760 }}
      locale={{ emptyText: '本期没有成交（只有决策/继续持有）' }}
    />
  );
}

function PeriodCellView({ cell }: { cell?: StrategyPeriodCell }) {
  if (!cell) return <Typography.Text type="secondary">—</Typography.Text>;
  const changes = cell.state_changes;
  const sortedPnl = [...cell.holdings_pnl].sort(
    (a, b) => (b.contribution ?? -Infinity) - (a.contribution ?? -Infinity),
  );
  const best = sortedPnl[0];
  const worst = sortedPnl[sortedPnl.length - 1];
  const soldCount = cell.holdings_pnl.filter((row) => row.status === 'sold').length;
  return (
    <Space direction="vertical" size={2} style={{ width: '100%' }}>
      <div style={{ fontSize: 11 }}>
        {changes.length > 0 ? (
          changes.map((change, index) => (
            <Tooltip key={`${change.date}-${change.state}-${index}`} title={reasonLabel(change.reason)}>
              <div>
                <span style={{ color: '#8c8c8c' }}>{change.date.slice(5)}</span>{' '}
                <span>{stateChangeText(change)}</span>
              </div>
            </Tooltip>
          ))
        ) : (
          stateTag(cell.state_end)
        )}
      </div>
      <span style={{ color: returnColor(cell.return), fontWeight: 600 }}>{fmtSignedPct(cell.return)}</span>
      <Typography.Text type="secondary" style={{ fontSize: 11 }}>
        买 {cell.buy_count} 笔 / 卖 {cell.sell_count} 笔 · 换手 {fmtPct(cell.turnover, 0)}
        {soldCount > 0 ? ` · 已卖出 ${soldCount} 只` : ''}
      </Typography.Text>
      {best && worst && best.code !== worst.code && (
        <Typography.Text type="secondary" style={{ fontSize: 11 }}>
          贡献最佳 {best.code} {fmtSignedPct(best.contribution)} · 贡献最差 {worst.code}{' '}
          {fmtSignedPct(worst.contribution)}
        </Typography.Text>
      )}
      <Typography.Text type="secondary" style={{ fontSize: 11 }}>期末持仓</Typography.Text>
      <div style={{ display: 'flex', gap: 4, fontSize: 10, color: '#8c8c8c' }}>
        <span style={{ flex: 1 }}>代码 / 名称</span>
        <span style={{ width: 32, textAlign: 'right' }}>权重</span>
        <span style={{ width: 52, textAlign: 'right' }}>ETF涨跌</span>
        <span style={{ width: 52, textAlign: 'right' }}>贡献</span>
      </div>
      <HoldingList rows={cell.holdings_end} limit={6} pnlMap={pnlMapOf(cell)} showContribution />
    </Space>
  );
}

function TradeTimeline({ trades }: { trades: StrategyLedgerTrade[] }) {
  if (!trades.length) {
    return <Typography.Text type="secondary" style={{ fontSize: 12 }}>本期没有成交（只有决策/继续持有）</Typography.Text>;
  }
  return (
    <Space direction="vertical" size={0} style={{ width: '100%' }}>
      {trades.map((trade) => (
        <div
          key={`${trade.trade_date}-${trade.code}-${trade.action}`}
          style={{ borderTop: '1px solid #f0f0f0', padding: '6px 0', width: '100%' }}
        >
          <div style={{ display: 'flex', gap: 4, alignItems: 'center', minWidth: 0 }}>
            <span style={{ fontFamily: 'monospace', fontSize: 12 }}>{trade.trade_date.slice(5)}</span>
            <Tag color={trade.action === 'buy' ? 'red' : 'green'} style={{ marginInlineEnd: 0 }}>
              {trade.action === 'buy' ? '买' : '卖'}
            </Tag>
            <span style={{ fontFamily: 'monospace', fontSize: 12 }}>{trade.code}</span>
            <Tooltip title={trade.name ?? trade.code}>
              <span style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', fontSize: 12 }}>
                {trade.name ?? '—'}
              </span>
            </Tooltip>
            <span style={{ color: returnColor(trade.delta_weight), fontSize: 12 }}>
              {fmtSignedPct(trade.delta_weight)}
            </span>
          </div>
          <div style={{ fontSize: 11, color: '#8c8c8c' }}>
            {trade.timing === 'close' ? '收盘' : '开盘'} · 成交价 {fmtNum(trade.price, 3)} · {reasonLabel(trade.reason)}
          </div>
        </div>
      ))}
    </Space>
  );
}

function PeriodBlock({ cell, strategy }: { cell?: StrategyPeriodCell; strategy: StrategyIdKey }) {
  const [showTrades, setShowTrades] = useState(false);
  if (!cell) {
    return (
      <div>
        <Tag color={STRATEGY_COLOR[strategy]}>{STRATEGY_LABEL[strategy]}</Tag>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>本期无数据</Typography.Text>
      </div>
    );
  }
  const pnlRows = [...cell.holdings_pnl].sort(
    (a, b) => (b.contribution ?? -Infinity) - (a.contribution ?? -Infinity),
  );
  return (
    <div style={{ height: '100%' }}>
      <Space size={6} wrap style={{ marginBottom: 4 }}>
        <Tag color={STRATEGY_COLOR[strategy]}>{STRATEGY_LABEL[strategy]}</Tag>
        <Tooltip title="官方策略净值口径；成交按决策日收盘再平衡，换仓日与按成交价重算可能有差异。">
          <Typography.Text style={{ color: returnColor(cell.return), fontWeight: 600, fontSize: 13 }}>
            本段净值涨跌幅 {fmtSignedPct(cell.return)}
          </Typography.Text>
        </Tooltip>
      </Space>
      <Typography.Text type="secondary" style={{ fontSize: 11, display: 'block', marginBottom: 6 }}>
        {cell.start} → {cell.end} · 期初 {cell.holdings_start.length} 只 · 期末 {cell.holdings_end.length} 只 ·
        买 {cell.buy_count} / 卖 {cell.sell_count}
      </Typography.Text>
      <Typography.Text type="secondary" style={{ fontSize: 11, display: 'block' }}>
        本期持仓盈亏（含已卖出）
      </Typography.Text>
      <Typography.Text type="secondary" style={{ fontSize: 10, display: 'block', marginBottom: 2 }}>
        贡献 = Σ(每日开盘权重 × ETF当日涨跌)，来自逐日持仓；ETF区间为持有期间复利，日均权重为持有日权重均值。
      </Typography.Text>
      <HoldingPnlList rows={pnlRows} />
      <Space size={8} wrap style={{ marginTop: 8, fontSize: 11 }}>
        <Typography.Text type="secondary">官方净值 {fmtSignedPct(cell.return)}</Typography.Text>
        <Typography.Text type="secondary">持仓贡献合计 {fmtSignedPct(cell.contribution_sum)}</Typography.Text>
        <Typography.Text type="secondary">差异 {fmtSignedPct(cell.contribution_gap)}</Typography.Text>
      </Space>
      <Typography.Text type="secondary" style={{ fontSize: 10, display: 'block', marginBottom: 4 }}>
        差异来自现金、权重变化、换手成本与官方净值口径，不能强行相加。
      </Typography.Text>
      <Button type="link" size="small" style={{ padding: 0 }} onClick={() => setShowTrades((value) => !value)}>
        {showTrades ? '收起逐笔成交' : `查看逐笔成交（${cell.trades.length} 笔）`}
      </Button>
      {showTrades && <TradeTimeline trades={cell.trades} />}
    </div>
  );
}

function PeriodExpanded({
  strategies,
}: {
  strategies: Partial<Record<StrategyIdKey, StrategyPeriodCell>>;
}) {
  return (
    <Row gutter={[16, 16]}>
      {(['core', 'gated', 'defense'] as StrategyIdKey[]).map((sid) => (
        <Col xs={24} xl={8} key={sid}>
          <PeriodBlock cell={strategies[sid]} strategy={sid} />
        </Col>
      ))}
    </Row>
  );
}

function MobilePeriods({
  periods,
}: {
  periods: Array<{ key: string; label: string; start: string; end: string; strategies: Partial<Record<StrategyIdKey, StrategyPeriodCell>> }>;
}) {
  const [page, setPage] = useState(1);
  const [expanded, setExpanded] = useState<string | null>(null);
  const pageSize = 5;
  const rows = periods.slice((page - 1) * pageSize, page * pageSize);
  return (
    <Space direction="vertical" size={10} style={{ width: '100%' }}>
      {rows.map((row) => (
        <Card
          key={row.key}
          size="small"
          title={
            <div>
              <div>{row.label}</div>
              <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                {row.start} → {row.end}
              </Typography.Text>
            </div>
          }
          extra={
            <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
              <Button
                size="small"
                type="text"
                onClick={() => setExpanded(expanded === row.key ? null : row.key)}
              >
                {expanded === row.key ? '收起' : '展开'}
              </Button>
            </div>
          }
        >
          <Space direction="vertical" size={10} style={{ width: '100%' }}>
            {(['core', 'gated', 'defense'] as StrategyIdKey[]).map((sid) => (
              <div
                key={sid}
                style={{
                  paddingTop: sid === 'core' ? 0 : 8,
                  borderTop: sid === 'core' ? undefined : '1px solid #f0f0f0',
                }}
              >
                <Tag color={STRATEGY_COLOR[sid]} style={{ marginBottom: 4 }}>
                  {STRATEGY_LABEL[sid]}
                </Tag>
                <PeriodCellView cell={row.strategies[sid]} />
              </div>
            ))}
            {expanded === row.key && <PeriodExpanded strategies={row.strategies} />}
          </Space>
        </Card>
      ))}
      <Pagination
        simple
        size="small"
        current={page}
        pageSize={pageSize}
        total={periods.length}
        onChange={setPage}
      />
    </Space>
  );
}

function AllStrategiesTable({ periods }: { periods: Array<{ key: string; label: string; start: string; end: string; strategies: Partial<Record<StrategyIdKey, StrategyPeriodCell>> }> }) {
  const screens = Grid.useBreakpoint();
  const isMobile = !screens.md;
  const rows = useMemo(() => [...periods].reverse(), [periods]);
  if (isMobile) {
    return <MobilePeriods periods={rows} />;
  }
  const columns: ColumnsType<(typeof rows)[number]> = [
    {
      title: '周期',
      width: 150,
      fixed: 'left',
      render: (_, row) => (
        <div>
          <div>{row.label}</div>
          <Typography.Text type="secondary" style={{ fontSize: 11 }}>{row.start} → {row.end}</Typography.Text>
        </div>
      ),
    },
    ...(['core', 'gated', 'defense'] as StrategyIdKey[]).map((sid) => ({
      title: <Tag color={STRATEGY_COLOR[sid]}>{STRATEGY_LABEL[sid]}</Tag>,
      width: 280,
      render: (_: unknown, row: (typeof rows)[number]) => <PeriodCellView cell={row.strategies[sid]} />,
    })),
  ];
  return (
    <Table
      size="small"
      rowKey="key"
      columns={columns}
      dataSource={rows}
      scroll={{ x: 1000 }}
      pagination={{ defaultPageSize: 10, showSizeChanger: true, pageSizeOptions: ['10', '20', '50'], showTotal: (total) => `共 ${total} 个周期` }}
      expandable={{
        expandedRowRender: (row) => <PeriodExpanded strategies={row.strategies} />,
      }}
    />
  );
}

function SegmentTable({ segments, days }: { segments: StrategyLedgerSegment[]; days: StrategyLedgerDay[] }) {
  const screens = Grid.useBreakpoint();
  const compact = !screens.md;
  const rows = useMemo(() => [...segments].reverse(), [segments]);
  const allColumns: ColumnsType<StrategyLedgerSegment> = [
    {
      key: 'decision',
      title: '决策 / 生效',
      width: 140,
      render: (_, row) => (
        <div>
          <div>{row.decision_date}</div>
          <Typography.Text type="secondary" style={{ fontSize: 11 }}>{row.start} → {row.end}</Typography.Text>
        </div>
      ),
    },
    { key: 'status', title: '状态', width: 72, render: (_, row) => stateTag(row.state) },
    { key: 'holdings', title: '期初持仓', width: 260, render: (_, row) => <HoldingList rows={row.holdings} /> },
    {
      key: 'trades',
      title: '成交',
      width: 100,
      render: (_, row) => (
        <Typography.Text style={{ fontSize: 12 }}>
          买 {row.buy_count} / 卖 {row.sell_count}
        </Typography.Text>
      ),
    },
    {
      key: 'return',
      title: '段收益',
      width: 90,
      align: 'right',
      render: (_, row) => <span style={{ color: returnColor(row.return) }}>{fmtSignedPct(row.return)}</span>,
    },
    { key: 'turnover', title: '换手', width: 80, align: 'right', render: (_, row) => fmtPct(row.turnover, 0) },
  ];
  const mobileKeys = ['decision', 'status', 'return', 'trades', 'turnover', 'holdings'];
  const columns = compact
    ? (mobileKeys
        .map((key) => allColumns.find((column) => column.key === key))
        .filter(Boolean) as ColumnsType<StrategyLedgerSegment>)
    : allColumns;
  return (
    <>
      {compact && (
        <Typography.Text type="secondary" style={{ display: 'block', fontSize: 11, marginBottom: 6 }}>
          表格可左右滑动查看期初持仓
        </Typography.Text>
      )}
      <Table<StrategyLedgerSegment>
      size="small"
      rowKey={(row) => `${row.decision_date}-${row.start}`}
      columns={columns}
      dataSource={rows}
      scroll={{ x: 820 }}
      pagination={{ defaultPageSize: 10, showSizeChanger: true, pageSizeOptions: ['10', '20', '50'], showTotal: (total) => `共 ${total} 段` }}
      expandable={{
        expandedRowRender: (row) => {
          const segmentDays = days.filter((day) => day.date >= row.start && day.date <= row.end);
          return (
            <Tabs
              size="small"
              items={[
                {
                  key: 'days',
                  label: '日度账本',
                  children: (
                    <Table<StrategyLedgerDay>
                      size="small"
                      rowKey="date"
                      dataSource={segmentDays}
                      pagination={false}
                      columns={[
                        { title: '日期', dataIndex: 'date', width: 100 },
                        { title: '状态', width: 76, render: (_, day) => stateTag(day.state) },
                        {
                          title: '开盘后持仓',
                          width: 280,
                          render: (_, day) => (
                            <HoldingList
                              rows={day.positions_start.map((position) => ({
                                code: position.code,
                                name: position.name,
                                weight: position.weight,
                              }))}
                            />
                          ),
                        },
                        {
                          title: '收盘后持仓',
                          width: 280,
                          render: (_, day) => (
                            <HoldingList
                              rows={day.positions.map((position) => ({
                                code: position.code,
                                name: position.name,
                                weight: position.weight,
                              }))}
                            />
                          ),
                        },
                        {
                          title: '当日成交',
                          width: 140,
                          render: (_, day) => (
                            <span style={{ fontSize: 12 }}>
                              买 {day.trades.filter((trade) => trade.action === 'buy').length} / 卖{' '}
                              {day.trades.filter((trade) => trade.action === 'sell').length}
                            </span>
                          ),
                        },
                        {
                          title: '官方日收益',
                          width: 100,
                          align: 'right',
                          render: (_, day) => (
                            <span style={{ color: returnColor(day.nav_day_return) }}>{fmtSignedPct(day.nav_day_return)}</span>
                          ),
                        },
                        {
                          title: '当日成交明细',
                          render: (_, day) => (
                            <Space size={4} wrap>
                              {day.trades.map((trade) => (
                                <Tag key={`${trade.code}-${trade.action}`} color={trade.action === 'buy' ? 'red' : 'green'}>
                                  {trade.action === 'buy' ? '买' : '卖'} {trade.code} {fmtSignedPct(trade.delta_weight)}
                                </Tag>
                              ))}
                              {!day.trades.length && <Typography.Text type="secondary">—</Typography.Text>}
                            </Space>
                          ),
                        },
                      ]}
                    />
                  ),
                },
                { key: 'trades', label: '原子成交', children: <TradesTable trades={row.trades} /> },
              ]}
            />
          );
        },
      }}
      />
    </>
  );
}

/** 交易记录默认视图：周/月汇总与单策略决策段全部从日度账本派生。 */
export default function LedgerTradesPanel() {
  const [params, setParams] = useSearchParams();
  const raw = params.get('strategy');
  const filter: Filter = raw === 'core' || raw === 'gated' || raw === 'defense' ? raw : 'all';
  const group = params.get('group') === 'month' ? 'month' : 'week';
  const rangeParam = params.get('range');
  const range: Range = rangeParam === '5y' || rangeParam === 'all' ? rangeParam : '3y';
  // 单策略明细默认最近 3 年；更早历史用「执行明细」按节点回看，避免一次拉 6MB+。
  const ledgerStart = useMemo(() => {
    const start = new Date();
    start.setFullYear(start.getFullYear() - 3);
    return start.toISOString().slice(0, 10);
  }, []);
  const summaryStart = useMemo(() => {
    if (range === 'all') return undefined;
    const start = new Date();
    start.setFullYear(start.getFullYear() - (range === '5y' ? 5 : 3));
    return start.toISOString().slice(0, 10);
  }, [range]);
  const summary = useStrategyLedgerSummary(group, summaryStart, undefined, filter === 'all');
  const single = useStrategyLedger(
    filter === 'all' ? 'core' : filter,
    ledgerStart,
    undefined,
    filter !== 'all',
  );

  const setFilter = (next: Filter) => {
    const nextParams = new URLSearchParams(params);
    if (next === 'all') nextParams.delete('strategy');
    else nextParams.set('strategy', next);
    setParams(nextParams, { replace: true });
  };
  const setGroup = (next: 'week' | 'month') => {
    const nextParams = new URLSearchParams(params);
    nextParams.set('group', next);
    setParams(nextParams, { replace: true });
  };
  const setRange = (next: Range) => {
    const nextParams = new URLSearchParams(params);
    if (next === '3y') nextParams.delete('range');
    else nextParams.set('range', next);
    setParams(nextParams, { replace: true });
  };

  const loading = filter === 'all' ? summary.isLoading : single.isLoading;
  const error = filter === 'all' ? summary.error : single.error;
  if (error) {
    return <Alert type="error" showIcon message="策略账本加载失败" description={String(error)} />;
  }

  return (
    <Card
      size="small"
      title={
        <Space size={8} wrap>
          <span>交易记录 · 日度账本</span>
          <Tag color="green">原子成交</Tag>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            周/月只是对日度成交与日度净值的聚合
          </Typography.Text>
        </Space>
      }
      extra={
        <Space size={8} wrap>
          <Segmented
            size="small"
            value={filter}
            onChange={(value) => setFilter(value as Filter)}
            options={[
              { label: '三策略', value: 'all' },
              { label: '原始', value: 'core' },
              { label: '年线', value: 'gated' },
              { label: '防御', value: 'defense' },
            ]}
          />
          {filter === 'all' && (
            <Segmented
              size="small"
              value={group}
              onChange={(value) => setGroup(value as 'week' | 'month')}
              options={[
                { label: '周度', value: 'week' },
                { label: '月度', value: 'month' },
              ]}
            />
          )}
          {filter === 'all' && (
            <Segmented
              size="small"
              value={range}
              onChange={(value) => setRange(value as Range)}
              options={[
                { label: '近3年', value: '3y' },
                { label: '近5年', value: '5y' },
                { label: '全部', value: 'all' },
              ]}
            />
          )}
          {filter !== 'all' && <Tag color="blue">决策段</Tag>}
        </Space>
      }
    >
      {loading && <Card size="small" loading />}
      {!loading && filter === 'all' && <AllStrategiesTable periods={summary.data?.periods ?? []} />}
      {!loading && filter !== 'all' && (
        <SegmentTable segments={single.data?.segments ?? []} days={single.data?.days ?? []} />
      )}
      <Typography.Text type="secondary" style={{ fontSize: 11, display: 'block', marginTop: 8 }}>
        周/月 = 自然周/自然月（三策略默认最近 3 年，可切换 5 年或全部历史）；单策略 = 决策段（默认最近 3 年，防御触发日收盘截断旧段，次一交易日开始新段）。
        成交统一按决策日收盘再平衡（卖出和买入同一收盘，不做日内往返）；展开行可核对每日持仓与每一笔买卖，
        本段净值涨跌幅按官方日净值复利。
      </Typography.Text>
    </Card>
  );
}
