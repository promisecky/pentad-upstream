import type { KlineBar, SharesPoint } from '../../api/types';
import type { FactorMeta } from './factorMeta';

export interface FactorExample {
  raw: number | null;
  lines: string[];
  note?: string;
}

const pct = (v: number | null | undefined, digits = 2) =>
  v == null || !Number.isFinite(v) ? '—' : `${v >= 0 ? '+' : ''}${(v * 100).toFixed(digits)}%`;
const num = (v: number | null | undefined, digits = 2) =>
  v == null || !Number.isFinite(v) ? '—' : v.toFixed(digits);

function validBars(bars: KlineBar[]): KlineBar[] {
  return bars.filter((b) => b.close != null);
}

function dailyVol20(bars: KlineBar[]): number | null {
  const closes = validBars(bars).map((b) => b.close as number);
  if (closes.length < 21) return null;
  const rets = [];
  for (let i = closes.length - 20; i < closes.length; i += 1) rets.push(closes[i] / closes[i - 1] - 1);
  const mean = rets.reduce((a, b) => a + b, 0) / rets.length;
  const sd = Math.sqrt(rets.reduce((a, b) => a + (b - mean) ** 2, 0) / rets.length);
  return sd * Math.sqrt(252);
}

export function buildExample(meta: FactorMeta, bars: KlineBar[], shares: SharesPoint[]): FactorExample {
  const valid = validBars(bars);
  const closes = valid.map((b) => b.close as number);
  const last = closes[closes.length - 1];

  if (meta.key === 'dd60') {
    if (closes.length < 60) return { raw: null, lines: [], note: '不足 60 根 K 线，因子缺失，rank_z 记 0。' };
    const high = Math.max(...closes.slice(-60));
    const raw = last / high - 1;
    return {
      raw,
      lines: [`收盘 ${num(last, 3)} / 近60日最高 ${num(high, 3)} − 1 = ${pct(raw)}`, `回撤越浅（越接近 0）→ 分位越高；当前值 ${pct(raw)}。`],
    };
  }

  if (meta.key === 'z20') {
    if (closes.length < 61) return { raw: null, lines: [], note: '不足 61 根 K 线，因子缺失，rank_z 记 0。' };
    const r20 = last / closes[closes.length - 21] - 1;
    const vol20 = dailyVol20(valid);
    if (vol20 == null || vol20 <= 0) return { raw: null, lines: [], note: '波动率无效，因子缺失。' };
    const raw = r20 / ((vol20 / Math.sqrt(252)) * Math.sqrt(20));
    return {
      raw,
      lines: [
        `r20 = ${num(last, 3)} / ${num(closes[closes.length - 21], 3)} − 1 = ${pct(r20)}`,
        `vol20 = ${(vol20 * 100).toFixed(2)}%（年化），20日波动 ≈ ${(vol20 / Math.sqrt(252) * Math.sqrt(20) * 100).toFixed(2)}%`,
        `z20 = ${pct(r20)} / ${(vol20 / Math.sqrt(252) * Math.sqrt(20) * 100).toFixed(2)}% = ${num(raw)}`,
      ],
    };
  }

  if (meta.key === 'r250') {
    if (closes.length < 251) {
      return { raw: null, lines: [], note: `只有 ${valid.length} 根 K 线，不足 251 根 → r250 缺失，rank_z 记 0（不扣分）。` };
    }
    const base = closes[closes.length - 251];
    const raw = last / base - 1;
    return { raw, lines: [`收盘 ${num(last, 3)} / 251根前收盘 ${num(base, 3)} − 1 = ${pct(raw)}`] };
  }

  if (meta.key === 'vol20') {
    const vol20 = dailyVol20(valid);
    if (vol20 == null) return { raw: null, lines: [], note: '不足 21 根 K 线，因子缺失。' };
    const rets = [];
    for (let i = closes.length - 20; i < closes.length; i += 1) rets.push(closes[i] / closes[i - 1] - 1);
    const mean = rets.reduce((a, b) => a + b, 0) / rets.length;
    const sd = Math.sqrt(rets.reduce((a, b) => a + (b - mean) ** 2, 0) / rets.length);
    return {
      raw: vol20,
      lines: [
        `近20日日收益标准差 σ = ${(sd * 100).toFixed(2)}%`,
        `vol20 = σ × √252 = ${(vol20 * 100).toFixed(2)}%`,
        `权重 −0.15：波动越低，分位越低（负 z），负负得正 → 加分。`,
      ],
    };
  }

  if (meta.key === 'flow_z_60') {
    const pts = shares.filter((p) => Number.isFinite(p.shares_yi)).slice(-60);
    if (pts.length < 21) return { raw: null, lines: [], note: '份额点不足 21 个，因子缺失。' };
    const flow5 = pts[pts.length - 1].shares_yi / pts[pts.length - 6].shares_yi - 1;
    const growths: number[] = [];
    for (let i = 5; i < pts.length; i += 1) growths.push(pts[i].shares_yi / pts[i - 5].shares_yi - 1);
    const mean = growths.reduce((a, b) => a + b, 0) / growths.length;
    const sd = Math.sqrt(growths.reduce((a, b) => a + (b - mean) ** 2, 0) / growths.length);
    const raw = sd > 0 ? (flow5 - mean) / sd : null;
    return {
      raw,
      lines: [
        `flow_5d = 最新份额 / 6 个点前 − 1 = ${pct(flow5)}`,
        `该 ETF 近60点 5日增速均值 ${pct(mean)}、标准差 ${(sd * 100).toFixed(2)}%`,
        `时间序列 z = (${pct(flow5)} − ${pct(mean)}) / ${(sd * 100).toFixed(2)}% = ${num(raw)}`,
        '再把这个值放到全市场截面排名；权重 −0.15，净流入越拥挤越扣分。',
      ],
    };
  }

  if (meta.key === 'amount_z_60') {
    if (valid.length < 60) return { raw: null, lines: [], note: '不足 60 根 K 线，因子缺失。' };
    const amounts = valid.slice(-60).map((b) => ((b.volume as number) * 100 * (b.close as number)) / 1e8);
    const mean = amounts.reduce((a, b) => a + b, 0) / amounts.length;
    const sd = Math.sqrt(amounts.reduce((a, b) => a + (b - mean) ** 2, 0) / amounts.length);
    const mean5 = amounts.slice(-5).reduce((a, b) => a + b, 0) / 5;
    const raw = sd > 0 ? (mean5 - mean) / sd : null;
    return {
      raw,
      lines: [
        `近5日均额 ${mean5.toFixed(2)} 亿 vs 近60日均额 ${mean.toFixed(2)} 亿`,
        `标准差 ${sd.toFixed(2)} 亿 → amount_z = ${num(raw)}`,
        '权重 −0.10：近期放量越明显，越扣分。',
      ],
    };
  }

  if (meta.key === 'hist_norm') {
    const bar = valid[valid.length - 1];
    const vol20 = dailyVol20(valid);
    if (bar?.hist == null || vol20 == null || vol20 <= 0) return { raw: null, lines: [], note: 'MACD 柱体或波动率缺失。' };
    const raw = bar.hist / (bar.close as number) / (vol20 / Math.sqrt(252));
    return {
      raw,
      lines: [
        `最新 MACD 柱体 ${bar.hist.toFixed(4)} / 收盘 ${num(bar.close, 3)} = ${((bar.hist / (bar.close as number)) * 100).toFixed(3)}%`,
        `日波动 = ${(vol20 / Math.sqrt(252) * 100).toFixed(3)}%`,
        `hist_norm = ${((bar.hist / (bar.close as number)) * 100).toFixed(3)}% / ${(vol20 / Math.sqrt(252) * 100).toFixed(3)}% = ${num(raw, 3)}`,
      ],
    };
  }

  // zero_cross_age
  const window = valid.slice(-60);
  if (window.length < 60) return { raw: null, lines: [], note: '不足 60 根 MACD 观察窗，因子缺失。' };
  let age = 60;
  let crossDate: string | null = null;
  for (let i = window.length - 1; i > 0; i -= 1) {
    const a = (window[i].dif ?? 0) - (window[i].dea ?? 0);
    const b = (window[i - 1].dif ?? 0) - (window[i - 1].dea ?? 0);
    if (a === 0 || b === 0) continue;
    if (Math.sign(a) !== Math.sign(b)) {
      age = window.length - 1 - i;
      crossDate = window[i].date;
      break;
    }
  }
  return {
    raw: age,
    lines: [
      crossDate ? `最近一次 DIF/DEA 变号：${crossDate}，距今 ${age} 根 K 线` : '60 根观察窗内没有穿轴 → age = 60（最高档）',
      '权重 +0.10：距上次穿轴越久/没穿过，越加分；刚穿轴（age=0）反而低分。',
    ],
  };
}
