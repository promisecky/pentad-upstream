import { Alert, Button, Card, Input, Space, Table, Tag, Tooltip, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useMemo, useState } from 'react';
import type { CoreFactor } from '../../api/types';
import { fmtNum, fmtPct, fmtSignedPct, returnColor } from '../common/format';
import ExpandedKline from './ExpandedKline';

export interface CoreRankRow {
  rank: number | null;
  code: string;
  name: string | null;
  score: number | null;
  pct: number | null;
  nodePct: number | null;
  status: 'hold' | 'buy' | 'target' | 'none';
  nodeRank: number | null;
  theme?: string | null;
  stage?: string | null;
  reasonText?: string | null;
  /** 六因子原始值/截面分/权重/贡献；收盘快照和实时排名都带。 */
  factors?: CoreFactor[] | null;
}

/** 当前持仓的排名摘要：即使掉出评分池，也要能看到节点→今日的变化。 */
export interface CoreHeldRank {
  code: string;
  name?: string | null;
  nodeRank: number | null;
  todayRank: number | null;
  status: 'hold' | 'buy';
}

function shortName(name?: string | null, max = 10) {
  if (!name) return '';
  return name.length > max ? `${name.slice(0, max)}…` : name;
}

function statusTag(row: CoreRankRow) {
  if (row.status === 'hold') return <Tag color="blue">持有</Tag>;
  if (row.status === 'buy') return <Tag color="red">新买入</Tag>;
  if (row.status === 'target') return <Tag color="orange">目标买入</Tag>;
  return <Typography.Text type="secondary" style={{ fontSize: 12 }}>未持有</Typography.Text>;
}

function rankTag(rank: number | null, holdTop: number, bufferRank: number, held: boolean) {
  if (rank == null) return <Tag>—</Tag>;
  const color = held && rank > bufferRank ? 'red' : rank <= holdTop ? 'gold' : 'blue';
  return <Tag color={color}>{rank}</Tag>;
}

function factorValue(factor: CoreFactor) {
  if (factor.value == null) return '—';
  if (factor.kind === 'pct') return fmtPct(factor.value, 1);
  if (factor.kind === 'days') return `${fmtNum(factor.value, 1)} 天`;
  return fmtNum(factor.value, 2);
}

function comparePct(a: CoreRankRow, b: CoreRankRow): number {
  if (a.pct == null && b.pct == null) return 0;
  if (a.pct == null) return -1;
  if (b.pct == null) return 1;
  return a.pct - b.pct;
}

function FactorDetail({ row }: { row: CoreRankRow }) {
  if (!row.factors?.length) {
    return (
      <Space direction="vertical" size={4} style={{ fontSize: 12 }}>
        <span>阶段：{row.stage ?? '—'}</span>
        <span>理由：{row.reasonText ?? '暂无因子拆解（未进入评分池）'}</span>
      </Space>
    );
  }
  return (
    <Space direction="vertical" size={6} style={{ width: '100%' }}>
      {row.reasonText && <Typography.Text type="secondary" style={{ fontSize: 12 }}>{row.reasonText}</Typography.Text>}
      <Table<CoreFactor>
        size="small"
        rowKey="key"
        pagination={false}
        dataSource={row.factors}
        columns={[
          { title: '因子', dataIndex: 'label', width: 130 },
          { title: '原始值', width: 100, align: 'right', render: (_, f) => factorValue(f) },
          { title: '截面分', width: 90, align: 'right', render: (_, f) => fmtNum(f.z, 2) },
          { title: '权重', width: 80, align: 'right', render: (_, f) => (f.weight == null ? '—' : fmtPct(f.weight, 0)) },
          {
            title: '贡献',
            width: 90,
            align: 'right',
            render: (_, f) => <span style={{ color: returnColor(f.contrib) }}>{fmtNum(f.contrib, 4)}</span>,
          },
        ]}
        locale={{ emptyText: '无因子拆解' }}
      />
      <Typography.Text type="secondary" style={{ fontSize: 11 }}>
        策略分 = Σ(截面分 × 权重) + 惩罚项；截面分是当日候选池内的相对位置，不是收益预测。
      </Typography.Text>
    </Space>
  );
}

/** 原始策略全量排名：实时/收盘共用；搜索、分页、因子拆解，持有行始终保留。 */
export default function CoreRankingCard({
  rows,
  held,
  mode,
  asOf,
  nodeDate,
  nextNode,
  rebalance,
  holdTop,
  bufferRank,
  loading,
  error,
  entryDateByCode,
}: {
  rows: CoreRankRow[];
  held: CoreHeldRank[];
  mode: 'live' | 'close';
  asOf?: string | null;
  nodeDate?: string | null;
  nextNode?: string | null;
  rebalance?: boolean;
  holdTop: number;
  bufferRank: number;
  loading: boolean;
  error: unknown;
  entryDateByCode: Map<string, string | null>;
}) {
  const [keyword, setKeyword] = useState('');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const sortedHeld = [...held].sort((a, b) => (a.todayRank ?? 9999) - (b.todayRank ?? 9999));
  const filtered = useMemo(() => {
    const text = keyword.trim().toLowerCase();
    if (!text) return rows;
    return rows.filter((row) => `${row.code} ${row.name ?? ''} ${row.theme ?? ''}`.toLowerCase().includes(text));
  }, [rows, keyword]);
  // 只做“按最新排名的下一节点预览”，不改变策略状态；排名变化后预览一起变。
  const heldCodes = new Set(held.map((row) => row.code));
  const previewKeep = held.filter((row) => row.todayRank != null && row.todayRank <= bufferRank);
  const previewSell = held.filter((row) => row.todayRank == null || row.todayRank > bufferRank);
  const previewBuy = rows
    .filter((row) => row.rank != null && !heldCodes.has(row.code))
    .slice(0, Math.max(0, holdTop - previewKeep.length));

  const columns: ColumnsType<CoreRankRow> = [
    {
      title: '排名',
      width: 64,
      render: (_, row) => rankTag(row.rank, holdTop, bufferRank, row.status !== 'none'),
    },
    { title: '代码', dataIndex: 'code', width: 78 },
    {
      title: '名称',
      dataIndex: 'name',
      width: 130,
      render: (name: string | null | undefined, row: CoreRankRow) => name ?? row.code,
    },
    { title: '策略分', dataIndex: 'score', width: 76, align: 'right', render: (v: number | null) => fmtNum(v, 3) },
    {
      title: '今日涨跌',
      dataIndex: 'pct',
      width: 96,
      align: 'right',
      sorter: comparePct,
      sortDirections: ['descend', 'ascend'],
      render: (v: number | null) => <span style={{ color: returnColor(v) }}>{fmtSignedPct(v)}</span>,
    },
    {
      title: (
        <Tooltip title="节点日收盘 → 现价；未持有=若节点买入至今">
          <span>节点涨跌</span>
        </Tooltip>
      ),
      dataIndex: 'nodePct',
      width: 88,
      align: 'right',
      render: (v: number | null) => <span style={{ color: returnColor(v) }}>{fmtSignedPct(v)}</span>,
    },
    { title: '状态', width: 88, render: (_, row) => statusTag(row) },
    {
      title: '排名变化',
      width: 108,
      render: (_, row) => {
        if (row.nodeRank == null) return <Typography.Text type="secondary">—</Typography.Text>;
        return (
          <Space size={4}>
            <Tag color="default">{row.nodeRank}</Tag>
            <Typography.Text type="secondary">→</Typography.Text>
            {rankTag(row.rank, holdTop, bufferRank, row.status !== 'none')}
          </Space>
        );
      },
    },
  ];

  if (error) {
    return <Alert type="error" showIcon message="原始策略排名加载失败" description={String(error)} />;
  }

  return (
    <Card
      size="small"
      title={
        <Space size={8} wrap>
          <span>原始策略排名</span>
          <Tag color={mode === 'live' ? 'processing' : 'default'}>
            {mode === 'live' ? '盘中实时' : '收盘快照'}
          </Tag>
          {rebalance != null && <Tag color={rebalance ? 'gold' : 'default'}>{rebalance ? '今日换仓节点' : '今日非换仓日'}</Tag>}
        </Space>
      }
      extra={
        <Space size={8} wrap>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {asOf ? `${mode === 'live' ? '行情' : '收盘'} ${asOf}` : '—'} · 节点 {nodeDate ?? '—'} · 下次 {nextNode ?? '—'}
          </Typography.Text>
        </Space>
      }
    >
      <Space size={6} wrap style={{ marginBottom: 8 }}>
        <Input.Search
          allowClear
          size="small"
          value={keyword}
          placeholder="搜索代码/名称/主题"
          style={{ width: 240 }}
          onSearch={(value) => {
            setKeyword(value);
            setPage(1);
          }}
          onChange={(event) => {
            setKeyword(event.target.value);
            setPage(1);
          }}
        />
        {keyword && (
          <Button
            size="small"
            onClick={() => {
              setKeyword('');
              setPage(1);
            }}
          >
            清除筛选
          </Button>
        )}
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {keyword ? `已按“${keyword}”筛选` : '支持全量搜索'}
        </Typography.Text>
      </Space>
      <Space size={[6, 6]} wrap style={{ marginBottom: 8 }}>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>持仓排名</Typography.Text>
        {sortedHeld.length > 0 ? (
          sortedHeld.map((row) => {
            const rank = row.todayRank;
            const color = rank == null || rank > bufferRank ? 'red' : rank <= holdTop ? 'gold' : 'blue';
            return (
              <Tooltip key={row.code} title={`节点 ${row.nodeRank ?? '—'} → 今日 ${rank ?? '掉出候选池'}；点击搜索`}>
                <Tag
                  color={color}
                  style={{ cursor: 'pointer' }}
                  onClick={() => {
                    setKeyword(row.code);
                    setPage(1);
                  }}
                >
                  {row.code} {shortName(row.name)} {rank ?? '—'}
                </Tag>
              </Tooltip>
            );
          })
        ) : (
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>当前空仓</Typography.Text>
        )}
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          全量 {rows.length} 只 · 当前筛选 {filtered.length} 只
        </Typography.Text>
      </Space>
      <Space size={[6, 6]} wrap style={{ marginBottom: 8 }}>
        <Tooltip title="按最新排名套用 top5 + 缓冲带 15 的规则；只在下一节点执行，盘中不调仓。">
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>下一节点预览</Typography.Text>
        </Tooltip>
        {previewBuy.length > 0 && (
          <span style={{ fontSize: 12 }}>
            买入：
            {previewBuy.map((row) => (
              <Tag key={row.code} color="red" style={{ marginInlineStart: 4 }}>
                {row.code} {shortName(row.name)} #{row.rank}
              </Tag>
            ))}
          </span>
        )}
        {previewSell.length > 0 && (
          <span style={{ fontSize: 12 }}>
            卖出：
            {previewSell.map((row) => (
              <Tag key={row.code} color="green" style={{ marginInlineStart: 4 }}>
                {row.code} {shortName(row.name)} {row.todayRank == null ? '掉出排名' : `#${row.todayRank}`}
              </Tag>
            ))}
          </span>
        )}
        {previewBuy.length === 0 && previewSell.length === 0 && (
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>当前持仓均在缓冲带内，下一节点预计不变。</Typography.Text>
        )}
      </Space>
      <Table<CoreRankRow>
        size="small"
        rowKey="code"
        loading={loading}
        columns={columns}
        dataSource={filtered}
        pagination={{
          current: page,
          pageSize,
          showSizeChanger: true,
          pageSizeOptions: ['20', '50', '100'],
          showTotal: (total) => `共 ${total} 只`,
          onChange: (nextPage, nextSize) => {
            setPage(nextPage);
            setPageSize(nextSize);
          },
        }}
        scroll={{ x: 760 }}
        onChange={(_pagination, _filters, _sorter, extra) => {
          if (extra.action === 'sort') setPage(1);
        }}
        locale={{ emptyText: keyword ? '没有匹配的 ETF' : '暂无排名数据' }}
        rowClassName={(row) => (row.status === 'none' ? '' : 'daily-row-active')}
        onRow={() => ({ style: { cursor: 'pointer' } })}
        expandable={{
          expandedRowRender: (row) => (
            <Space direction="vertical" size={12} style={{ width: '100%' }}>
              <FactorDetail row={row} />
              <ExpandedKline
                code={row.code}
                nodeDate={nodeDate}
                entryDate={entryDateByCode.get(row.code) ?? nodeDate}
              />
            </Space>
          ),
          rowExpandable: () => true,
          expandRowByClick: true,
        }}
      />
      <Typography.Text type="secondary" style={{ fontSize: 11, display: 'block', marginTop: 8 }}>
        前 {holdTop} 名是新买入区；已持有排名 ≤ {bufferRank} 继续持有，跌出 {bufferRank} 下次节点卖出。
        持有行已并入全量列表；展开行可看六因子与贡献。
      </Typography.Text>
    </Card>
  );
}
