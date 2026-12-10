import { Space, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import type { ReactNode } from 'react';
import type { CoreFactor } from '../../api/types';
import { fmtSignedPct, returnColor } from '../common/format';
import ExpandedKline from './ExpandedKline';
import FactorDetailTable from './FactorDetailTable';
import StrategyRankingCard, {
  type RankingHeldChip,
  type RankingPreview,
  type RankingRowBase,
} from './StrategyRankingCard';

export interface CoreRankRow extends RankingRowBase {
  nodePct: number | null;
  status: 'hold' | 'buy' | 'target' | 'none';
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

function statusTag(row: CoreRankRow) {
  if (row.status === 'hold') return <Tag color="blue">持有</Tag>;
  if (row.status === 'buy') return <Tag color="red">新买入</Tag>;
  if (row.status === 'target') return <Tag color="orange">目标买入</Tag>;
  return <Typography.Text type="secondary" style={{ fontSize: 12 }}>未持有</Typography.Text>;
}

function FactorDetail({ row }: { row: CoreRankRow }) {
  return (
    <Space direction="vertical" size={6} style={{ width: '100%' }}>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        阶段：{row.stage ?? '—'} · {row.reasonText ?? '暂无因子拆解（未进入评分池）'}
      </Typography.Text>
      <FactorDetailTable
        factors={row.factors ?? []}
        formula="策略分 = Σ(截面分 × 权重) + 惩罚项；截面分是当日候选池内的相对位置，不是收益预测。"
      />
    </Space>
  );
}

/** 进攻策略全量排名：实时/收盘共用；搜索、分页、因子拆解，持有行始终保留。 */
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
  progress,
  preview,
  heldLabel,
  prevRankAvailable,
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
  progress?: ReactNode;
  /** 后端算好的下一节点预估；缺省时才退回本地按排名推导（兼容旧缓存）。 */
  preview?: RankingPreview;
  heldLabel?: string;
  prevRankAvailable?: boolean;
}) {
  const sortedHeld = [...held].sort((a, b) => (a.todayRank ?? 9999) - (b.todayRank ?? 9999));
  const heldCodes = new Set(held.map((row) => row.code));
  const previewKeep = held.filter((row) => row.todayRank != null && row.todayRank <= bufferRank);
  const previewSell = held.filter((row) => row.todayRank == null || row.todayRank > bufferRank);
  const previewBuy = rows
    .filter((row) => row.rank != null && !heldCodes.has(row.code))
    .slice(0, Math.max(0, holdTop - previewKeep.length));
  const effectivePreview: RankingPreview =
    preview ?? {
      buy: previewBuy.map((row) => ({
        code: row.code,
        name: row.name,
        extra: row.rank != null ? `#${row.rank}` : null,
      })),
      sell: previewSell.map((row) => ({
        code: row.code,
        name: row.name,
        extra: row.todayRank == null ? '掉出排名' : `#${row.todayRank}`,
      })),
    };
  const rankTone = (row: CoreRankRow) => {
    if (row.rank == null) return 'default';
    if (row.isHeld && row.rank > bufferRank) return 'red';
    if (row.rank <= holdTop) return 'gold';
    return 'blue';
  };
  const heldTone = (row: CoreHeldRank) => {
    if (row.todayRank == null || row.todayRank > bufferRank) return 'red';
    return row.todayRank <= holdTop ? 'gold' : 'blue';
  };
  const heldChips: RankingHeldChip[] = sortedHeld.map((row) => ({
    code: row.code,
    name: row.name,
    rank: row.todayRank,
    nodeRank: row.nodeRank,
    tone: heldTone(row),
  }));
  const extraColumns: ColumnsType<CoreRankRow> = [
    {
      title: '节点涨跌',
      dataIndex: 'nodePct',
      width: 72,
      align: 'right',
      render: (value: number | null) => <span style={{ color: returnColor(value) }}>{fmtSignedPct(value)}</span>,
    },
  ];

  return (
    <StrategyRankingCard<CoreRankRow>
      title="进攻策略排名"
      tags={
        <Tag color={mode === 'live' ? 'processing' : 'default'}>
          {mode === 'live' ? '盘中实时' : '收盘快照'}
        </Tag>
      }
      meta={`数据日 ${asOf ?? '—'} · 节点 ${nodeDate ?? '—'} · 下次 ${nextNode ?? '—'}`}
      rows={rows}
      totalLabel="评分池"
      scoreLabel="策略分"
      rankTone={rankTone}
      renderStatus={(row) => statusTag(row)}
      extraColumns={extraColumns}
      held={heldChips}
      heldLabel={heldLabel}
      heldEmpty="当前空仓"
      preview={effectivePreview}
      prevRankAvailable={prevRankAvailable}
      loading={loading}
      error={error}
      errorTitle="进攻策略排名加载失败"
      progress={progress}
      emptyText="暂无排名数据"
      rowClassName={(row) => (row.status === 'none' ? '' : 'daily-row-active')}
      expandedRowRender={(row) => (
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <FactorDetail row={row} />
          <ExpandedKline
            code={row.code}
            nodeDate={nodeDate}
            entryDate={entryDateByCode.get(row.code) ?? undefined}
          />
        </Space>
      )}
      footer={`前 ${holdTop} 名是新买入区；已持有排名 ≤ ${bufferRank} 继续持有，跌出 ${bufferRank} 下次节点卖出。排名变化 = 前一交易日 → 今日（按交易日，不是买入节点）；昨日未入池显示「昨未入池」。${
        rebalance == null ? '' : rebalance ? '今日为换仓节点。' : '今日非换仓日。'
      }`}
    />
  );
}
