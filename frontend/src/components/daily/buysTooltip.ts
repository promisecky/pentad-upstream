import type { DailyBuyFlow } from '../../api/types';

const MUTED = 'var(--pentad-muted)';

function fmtYi(value: number | null): string {
  if (value == null) return '—';
  return `${value > 0 ? '+' : ''}${value.toFixed(2)} 亿`;
}

function fmtPct(value: number | null): string {
  if (value == null) return '—';
  return `${value > 0 ? '+' : ''}${(value * 100).toFixed(2)}%`;
}

/** 历史走势 tooltip 的买入块: 当日新买入的 ETF 与份额增减; 非换仓日提示无新买入。 */
export function buysHtml(buys: DailyBuyFlow[] | undefined): string {
  const header = '<div style="margin-top:6px;border-top:1px solid var(--pentad-border);padding-top:6px">';
  if (!buys || buys.length === 0) {
    return `${header}<span style="color:${MUTED}">当日无新买入（持仓延续上一节点）</span></div>`;
  }
  const rows = buys.map((buy) => {
    const split = buy.share_split_5d > 0 ? '（含折算）' : '';
    const shares = buy.shares_yi == null ? '—' : `${buy.shares_yi.toFixed(2)} 亿`;
    return (
      `<div style="line-height:20px">买入 <b>${buy.code}</b> ${buy.name ?? ''} · 份额 ${shares}${split}` +
      ` · 较前日 ${fmtYi(buy.delta_yi)} · 5日 ${fmtPct(buy.flow_5d)}</div>`
    );
  });
  return `${header}${rows.join('')}</div>`;
}
