import { Space, Tag, Tooltip, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import type { CoreFactor, DefenseBasket, DefenseCandidate, DefenseRound, StrategyEntityToday } from '../../api/types';
import { fmtNum, fmtPct, fmtSignedPct, returnColor } from '../common/format';
import ExpandedKline from './ExpandedKline';
import FactorDetailTable from './FactorDetailTable';
import StrategyRankingCard, { type RankingHeldChip, type RankingRowBase } from './StrategyRankingCard';

interface DefenseRankRow extends RankingRowBase {
  candidate?: DefenseCandidate;
  holding?: StrategyEntityToday['holdings'][number];
  theme: string;
  down_capture: number | null;
  down_excess: number | null;
  selected: boolean;
  statusText: string;
}

function shortName(name?: string | null, max = 10): string {
  if (!name) return '';
  return name.length > max ? `${name.slice(0, max)}…` : name;
}

function corrWithText(row: DefenseCandidate, names: Map<string, string | null>): string | null {
  if (!row.corr_with) return null;
  const name = names.get(row.corr_with);
  return `${row.corr_with}${name ? ` ${shortName(name)}` : ''}`;
}

function defenseFactors(row: DefenseCandidate): CoreFactor[] {
  const parts = row.score_parts;
  if (!parts) return [];
  return [
    {
      key: 'down_capture',
      label: '下跌捕获',
      kind: 'num',
      value: row.down_capture,
      z: parts.down_capture,
      weight: 0.2,
      contrib: Number((parts.down_capture * 0.2).toFixed(4)),
    },
    {
      key: 'down_excess',
      label: '下跌超额',
      kind: 'pct',
      value: row.down_excess,
      z: parts.down_excess,
      weight: 0.2,
      contrib: Number((parts.down_excess * 0.2).toFixed(4)),
    },
    {
      key: 'beta',
      label: 'Beta',
      kind: 'num',
      value: row.beta,
      z: parts.beta,
      weight: 0.2,
      contrib: Number((parts.beta * 0.2).toFixed(4)),
    },
    {
      key: 'vol',
      label: '60日波动',
      kind: 'pct',
      value: row.vol,
      z: parts.vol,
      weight: 0.2,
      contrib: Number((parts.vol * 0.2).toFixed(4)),
    },
    {
      key: 'dd120',
      label: '120日回撤',
      kind: 'pct',
      value: row.dd120,
      z: parts.dd120,
      weight: 0.2,
      contrib: Number((parts.dd120 * 0.2).toFixed(4)),
    },
  ];
}

function details(row: DefenseRankRow, names: Map<string, string | null>) {
  const candidate = row.candidate;
  if (!candidate) {
    return (
      <Space direction="vertical" size={6} style={{ width: '100%' }}>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          当前持仓不在最新防御候选池；保留历史持仓，按账本执行，不参与本次排名。
        </Typography.Text>
      </Space>
    );
  }
  const withText = corrWithText(candidate, names);
  return (
    <Space direction="vertical" size={6} style={{ width: '100%' }}>
      <Space size={20} wrap style={{ fontSize: 12 }}>
        <span>主题：{candidate.theme}</span>
        <span>最大相关：{withText ? `${withText} ${fmtNum(candidate.corr_max, 2)}` : '—'}</span>
        <span>最新成交额：{fmtNum(candidate.amount_yi, 2)} 亿</span>
        <span>状态：{candidate.status}</span>
      </Space>
      <FactorDetailTable
        factors={defenseFactors(candidate)}
        formula="防御分 = 五项截面分均值；截面分越高越好，和进攻策略分不是同一口径。"
      />
    </Space>
  );
}

/** 今日涨跌取用：实时行情快照或全量排名行内嵌行情，两者都只需 pct。 */
interface QuotePct {
  pct: number | null;
}

/** 防御策略排名：与进攻策略共用标题/搜索/当前持仓/下一节点预览/表格列顺序，保留防御因子列。 */
export default function DefenseRankingCard({
  data,
  quotes,
  currentHoldings,
  currentState,
  loading,
  error,
  nodeDate,
  nextNode,
  entryDateByCode,
  heldLabel,
  prevRankAvailable,
  round,
}: {
  data?: DefenseBasket;
  quotes?: Record<string, QuotePct>;
  currentHoldings?: StrategyEntityToday['holdings'];
  currentState?: 'normal' | 'cash' | 'defense' | null;
  loading: boolean;
  error: unknown;
  nodeDate?: string | null;
  nextNode?: string | null;
  entryDateByCode: Map<string, string | null>;
  heldLabel?: string;
  prevRankAvailable?: boolean;
  /** 本轮换仓清单；与操作卡同源，状态列展示 目标买入/目标卖出/减仓/持有。 */
  round?: DefenseRound | null;
}) {
  const ranking = data?.ranking ?? [];
  const roundActive = Boolean(round && round.phase !== 'booked');
  type RoundAction = { action: 'buy' | 'sell' | 'trim' | 'hold'; prev: number | null; target: number | null };
  const roundAction = new Map<string, RoundAction>();
  if (roundActive && round) {
    for (const item of round.buy) {
      roundAction.set(item.code, { action: 'buy', prev: item.prev_weight ?? null, target: item.target_weight ?? null });
    }
    for (const item of round.sell) {
      roundAction.set(item.code, { action: 'sell', prev: item.prev_weight ?? null, target: item.target_weight ?? null });
    }
    for (const item of round.trim) {
      roundAction.set(item.code, { action: 'trim', prev: item.prev_weight ?? null, target: item.target_weight ?? null });
    }
    for (const item of round.hold) {
      roundAction.set(item.code, { action: 'hold', prev: item.prev_weight ?? null, target: item.target_weight ?? null });
    }
  }
  const currentEquity = (currentHoldings ?? []).filter((row) => row.code !== '511010');
  const holdingByCode = new Map(currentEquity.map((row) => [row.code, row]));
  const rankByCode = new Map(ranking.map((row) => [row.code, row.rank]));
  const nameByCode = new Map<string, string | null>();
  for (const row of ranking) nameByCode.set(row.code, row.name);
  for (const pick of data?.picks ?? []) nameByCode.set(pick.code, pick.name);
  for (const holding of currentEquity) nameByCode.set(holding.code, holding.name);

  const defenseActive = currentState === 'defense';
  const selectedCodes = new Set(ranking.filter((row) => row.selected).map((row) => row.code));
  const selectedLabel = ranking
    .filter((row) => row.selected)
    .map((row) => `${row.code}${row.name ? ` ${shortName(row.name, 6)}` : ''}`)
    .join('、');
  const currentCodes = new Set(currentEquity.map((row) => row.code));
  const previewIn = ranking.filter((row) => row.selected && !currentCodes.has(row.code));
  const previewOut = currentEquity.filter((row) => !selectedCodes.has(row.code));

  const rows: DefenseRankRow[] = ranking.map((candidate) => {
    const holding = holdingByCode.get(candidate.code);
    const pct = quotes?.[candidate.code]?.pct ?? candidate.last_pct ?? holding?.day_return ?? null;
    return {
      rank: candidate.rank,
      code: candidate.code,
      name: candidate.name,
      score: candidate.score,
      pct,
      status: candidate.selected ? 'selected' : 'candidate',
      prevRank: defenseActive ? (candidate.prev_rank ?? null) : null,
      currentRank: candidate.rank,
      isHeld: Boolean(holding),
      theme: candidate.theme,
      candidate,
      holding,
      down_capture: candidate.down_capture,
      down_excess: candidate.down_excess,
      selected: candidate.selected,
      statusText: candidate.status,
    };
  });

  for (const holding of currentEquity) {
    if (rankByCode.has(holding.code)) continue;
    rows.push({
      rank: null,
      code: holding.code,
      name: holding.name,
      score: holding.score ?? null,
      pct: quotes?.[holding.code]?.pct ?? holding.day_return ?? null,
      status: 'held',
      prevRank: null,
      currentRank: null,
      isHeld: true,
      theme: '—',
      holding,
      down_capture: holding.down_capture ?? null,
      down_excess: holding.down_excess ?? null,
      selected: false,
      statusText: '当前持仓不在最新候选池',
    });
  }
  rows.sort((a, b) => (a.rank ?? 9999) - (b.rank ?? 9999) || a.code.localeCompare(b.code));

  const statusKind = (candidate?: DefenseCandidate): string => {
    if (!candidate) return 'candidate';
    if (candidate.status_kind) return candidate.status_kind;
    // 兼容旧 payload：没有 status_kind 时按后端状态文案归类。
    if (candidate.status === 'MA60 水下') return 'ma60_below';
    if (candidate.status === 'top3 已满') return 'top3_full';
    if (candidate.status?.startsWith('相关性')) return 'corr';
    if (candidate.selected) return 'selected';
    return 'candidate';
  };

  const renderStatus = (row: DefenseRankRow) => {
    const hit = roundAction.get(row.code);
    if (hit) {
      const info = {
        buy: { text: '目标买入', color: 'red', title: '本轮目标篮子新进：账本当前未持有，收盘确认后买入。' },
        sell: { text: '目标卖出', color: 'green', title: '本轮目标篮子剔除：当前持有，收盘确认后卖出。' },
        trim: { text: '减仓', color: 'orange', title: '本轮目标篮子保留但权重调整，收盘确认后按目标权重建仓。' },
        hold: { text: '持有', color: 'default', title: '本轮目标篮子保留且权重不变。' },
      }[hit.action];
      const weight =
        hit.action === 'sell'
          ? hit.prev != null
            ? `当前 ${fmtPct(hit.prev, 1)}`
            : ''
          : hit.target != null && hit.prev != null && Math.abs(hit.prev - hit.target) > 1e-4
            ? `${fmtPct(hit.prev, 1)}→${fmtPct(hit.target, 1)}`
            : hit.target != null
              ? `${fmtPct(hit.target, 1)}`
              : '';
      return (
        <Tooltip title={weight ? `${info.title}（权重 ${weight}）` : info.title}>
          <Tag color={info.color}>{info.text}</Tag>
        </Tooltip>
      );
    }
    if (row.selected) {
      return <Tag color={currentState === 'defense' ? 'green' : 'default'}>{currentState === 'defense' ? '入选' : '候选入选'}</Tag>;
    }
    if (row.isHeld) {
      return (
        <Tooltip title={row.statusText}>
          <Tag color="orange">当前持仓</Tag>
        </Tooltip>
      );
    }
    const candidate = row.candidate;
    if (!candidate) return <Tag>候选</Tag>;
    const kind = statusKind(candidate);
    if (kind === 'ma60_below') {
      return (
        <Tooltip title="MA60 水下：收盘价低于自身 MA60，选 top3 时跳过；不影响防御分排名。">
          <Tag color="blue">水下</Tag>
        </Tooltip>
      );
    }
    if (kind === 'top3_full') {
      return (
        <Tooltip title={`防御 top3 已满${selectedLabel ? `：已选 ${selectedLabel}` : ''}；其余候选不再入选。`}>
          <Tag>满额</Tag>
        </Tooltip>
      );
    }
    if (kind === 'corr') {
      const withName = candidate.corr_with
        ? `${candidate.corr_with}${nameByCode.get(candidate.corr_with) ? ` ${shortName(nameByCode.get(candidate.corr_with), 8)}` : ''}`
        : null;
      return (
        <Tooltip
          title={`${candidate.status}${withName ? `；与已选 ${withName} 正相关，超过 ${data?.corr_cap ?? 0.8} 上限` : ''}，跳过。`}
        >
          <Tag color="orange">相关</Tag>
        </Tooltip>
      );
    }
    return <Tag>候选</Tag>;
  };

  const rankTone = (row: DefenseRankRow) => {
    if (row.selected) return 'green';
    if (row.isHeld) return 'orange';
    return row.rank == null ? 'default' : 'blue';
  };

  const heldChips: RankingHeldChip[] = currentEquity.map((holding) => ({
    code: holding.code,
    name: holding.name,
    rank: rankByCode.get(holding.code) ?? null,
    nodeRank: defenseActive ? (holding.node_rank ?? null) : null,
    weight: holding.weight,
    tone: selectedCodes.has(holding.code) ? 'green' : 'orange',
  }));
  if (data?.treasury) {
    heldChips.push({
      code: data.treasury.code,
      name: data.treasury.name,
      rank: null,
      weight: data.treasury.weight,
      tone: 'orange',
      searchable: false,
    });
  }

  const preview =
    currentState !== 'defense'
      ? {
          buy: [],
          sell: [],
          note: data?.risk
            ? '风险成立：收盘确认后次日买入防御篮子，盘中不调仓。'
            : '风险未成立，继续沿用进攻策略；下一节点复核。',
        }
      : !data?.risk
        ? { buy: [], sell: [], note: '风险已解除，下一节点恢复进攻策略。' }
        : {
            buy: previewIn.map((row) => ({
              code: row.code,
              name: row.name,
              extra: row.rank != null ? `#${row.rank}` : null,
            })),
            sell: previewOut.map((row) => ({ code: row.code, name: row.name })),
          };

  const extraColumns: ColumnsType<DefenseRankRow> = [
    {
      title: (
        <Tooltip title="下跌捕获 < 1 表示跌得比沪深300少；越小越抗跌。">
          <span>下跌捕获</span>
        </Tooltip>
      ),
      dataIndex: 'down_capture',
      width: 72,
      align: 'right',
      render: (value: number | null) => (value == null ? '—' : fmtNum(value, 3)),
    },
    {
      title: (
        <Tooltip title="下跌日相对沪深300的超额收益；正值表示跑赢。">
          <span>下跌超额</span>
        </Tooltip>
      ),
      dataIndex: 'down_excess',
      width: 72,
      align: 'right',
      render: (value: number | null) => (
        <span style={{ color: returnColor(value) }}>{value == null ? '—' : fmtSignedPct(value)}</span>
      ),
    },
  ];

  return (
    <StrategyRankingCard<DefenseRankRow>
      title="防御策略排名"
      tags={
        <Tag color={currentState === 'defense' ? 'orange' : 'default'}>
          {currentState === 'defense' ? '防御中' : currentState === 'cash' ? '空仓' : '正常'}
        </Tag>
      }
      meta={`数据日 ${data?.as_of ?? '—'} · 节点 ${nodeDate ?? '—'} · 下次 ${nextNode ?? '—'}${
        round
          ? ` · 本轮${round.phase === 'close' ? '已锁定' : round.phase === 'booked' ? '已入账' : '盘中预估'}${round.trigger ? '（触发）' : ''}`
          : ''
      }`}
      rows={rows}
      totalLabel="候选池"
      scoreLabel="防御分"
      rankTone={rankTone}
      renderStatus={renderStatus}
      extraColumns={extraColumns}
      held={currentState === 'defense' ? heldChips : []}
      heldLabel={heldLabel}
      heldEmpty={currentState === 'cash' ? '当前空仓' : '当前正常，未持有防御篮子'}
      preview={preview}
      prevRankAvailable={prevRankAvailable}
      loading={loading}
      error={error}
      errorTitle="防御策略排名加载失败"
      emptyText="暂无防御候选"
      rowClassName={(row) => (row.selected || row.isHeld ? 'daily-row-active' : '')}
      expandedRowRender={(row) => (
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          {details(row, nameByCode)}
          <ExpandedKline
            code={row.code}
            nodeDate={nodeDate}
            entryDate={entryDateByCode.get(row.code) ?? undefined}
          />
        </Space>
      )}
      footer={`硬底线后按防御分排序；相关上限 ${data?.corr_cap ?? 0.8}，流动性门槛 ${
        data?.liquidity_cutoff_yi != null ? `${fmtNum(data.liquidity_cutoff_yi, 3)} 亿` : '—'
      }；状态：入选=进入前3，满额=top3 已满，水下=低于 MA60，相关=与已选 > ${data?.corr_cap ?? 0.8} 而跳过。防御分看下跌捕获/Beta/波动/回撤，和进攻策略分不是同一口径；排名变化 = 前一交易日 → 今日，防御 active 时对全部候选显示，昨日未入池显示「昨未入池」。${roundActive ? ' 本轮清单与操作卡同源：目标买入=新进，目标卖出=剔除，减仓=保留但调权。' : ''}`}
    />
  );
}
