import type { EChartsOption } from 'echarts';
import type { KlineBar, SharesPoint } from '../../api/types';
import type { FactorMeta } from './factorMeta';

const UP = '#f5222d';
const DOWN = '#52c41a';
const DIF = '#1677ff';
const DEA = '#fa8c16';
const MUTED = '#8c8c8c';
const MARK = '#1677ff';

function emptyChart(text = '数据不足'): EChartsOption {
  return {
    title: { text, left: 'center', top: 'middle', textStyle: { color: MUTED, fontSize: 12, fontWeight: 'normal' } },
  } as EChartsOption;
}

function validBars(bars: KlineBar[]): KlineBar[] {
  return bars.filter((b) => b.open != null && b.close != null && b.high != null && b.low != null);
}

/** 价格 K 线: 真实案例可缩放; 正/负案例静态。 */
export function buildPriceOption(meta: FactorMeta, bars: KlineBar[], interactive: boolean): EChartsOption {
  const valid = validBars(bars);
  if (valid.length < 2) return emptyChart();
  const shown = valid.slice(-(interactive ? (meta.key === 'r250' ? 320 : 120) : 80));
  const dates = shown.map((b) => b.date);
  const candles = shown.map((b) => [b.open, b.close, b.low, b.high]);

  const lines: Record<string, unknown>[] = [];
  const areas: unknown[] = [];
  if (meta.key === 'dd60' && shown.length >= 60) {
    const win = shown.slice(-60);
    const high = Math.max(...win.map((b) => b.close as number));
    lines.push({ yAxis: high, lineStyle: { color: MARK, type: 'dashed', width: 1 }, label: { formatter: `60日最高 ${high.toFixed(3)}`, position: 'insideEndTop', color: MARK, fontSize: 9 } });
    areas.push([{ xAxis: win[0].date, itemStyle: { color: 'rgba(22,119,255,0.06)' } }, { xAxis: win[win.length - 1].date, label: { show: true, formatter: '近60日', position: 'insideTop', color: MARK, fontSize: 9 } }]);
  }
  if (meta.key === 'z20' && shown.length >= 21) {
    const base = shown[shown.length - 21];
    const win = shown.slice(-20);
    lines.push({ yAxis: base.close, lineStyle: { color: MARK, type: 'dashed', width: 1 }, label: { formatter: `20日前 ${(base.close as number).toFixed(3)}`, position: 'insideEndTop', color: MARK, fontSize: 9 } });
    areas.push([{ xAxis: win[0].date, itemStyle: { color: 'rgba(22,119,255,0.06)' } }, { xAxis: win[win.length - 1].date, label: { show: true, formatter: '近20日', position: 'insideTop', color: MARK, fontSize: 9 } }]);
  }
  if (meta.key === 'vol20' && shown.length >= 20) {
    const win = shown.slice(-20);
    areas.push([{ xAxis: win[0].date, itemStyle: { color: 'rgba(22,119,255,0.08)' } }, { xAxis: win[win.length - 1].date, label: { show: true, formatter: '近20日波动窗口', position: 'insideTop', color: MARK, fontSize: 9 } }]);
  }
  if (meta.key === 'r250' && shown.length >= 251) {
    const base = shown[shown.length - 251];
    const win = shown.slice(-251);
    lines.push({ yAxis: base.close, lineStyle: { color: MARK, type: 'dashed', width: 1 }, label: { formatter: `251根前 ${(base.close as number).toFixed(3)}`, position: 'insideEndTop', color: MARK, fontSize: 9 } });
    areas.push([{ xAxis: win[0].date, itemStyle: { color: 'rgba(22,119,255,0.04)' } }, { xAxis: win[win.length - 1].date, label: { show: true, formatter: '近251日', position: 'insideTop', color: MARK, fontSize: 9 } }]);
  }

  return {
    animation: false,
    tooltip: { trigger: 'axis', axisPointer: { type: 'cross' } },
    grid: { left: 50, right: 16, top: 16, bottom: interactive ? 46 : 24 },
    xAxis: { type: 'category', data: dates, boundaryGap: true, axisLabel: { fontSize: 9, hideOverlap: true } },
    yAxis: { scale: true, splitNumber: 3, axisLabel: { fontSize: 9 } },
    dataZoom: interactive
      ? [{ type: 'inside', xAxisIndex: 0 }, { type: 'slider', xAxisIndex: 0, height: 12, bottom: 4 }]
      : undefined,
    series: [
      {
        type: 'candlestick',
        name: '日K',
        data: candles,
        itemStyle: { color: UP, color0: DOWN, borderColor: UP, borderColor0: DOWN },
        markLine: lines.length ? { silent: true, symbol: 'none', data: lines } : undefined,
        markArea: areas.length ? { silent: true, data: areas } : undefined,
      },
    ],
  } as EChartsOption;
}

/** 成交量/成交额面板: 5 日均与 60 日均。amount 因子显示成交额, 其他显示成交量。 */
export function buildVolumeOption(meta: FactorMeta, bars: KlineBar[]): EChartsOption {
  const valid = validBars(bars).filter((b) => b.volume != null).slice(-60);
  if (valid.length < 5) return emptyChart();
  const isAmount = meta.key === 'amount_z_60';
  const dates = valid.map((b) => b.date);
  const values = valid.map((b) => (isAmount ? ((b.volume as number) * 100 * (b.close as number)) / 1e8 : b.volume as number));
  const mean60 = values.reduce((a, b) => a + b, 0) / values.length;
  const mean5 = values.slice(-5).reduce((a, b) => a + b, 0) / Math.min(5, values.length);
  return {
    animation: false,
    tooltip: { trigger: 'axis' },
    grid: { left: 46, right: 10, top: 10, bottom: 22 },
    xAxis: { type: 'category', data: dates, axisLabel: { fontSize: 8, hideOverlap: true } },
    yAxis: {
      scale: true,
      splitNumber: 1,
      axisLabel: {
        fontSize: 8,
        formatter: isAmount ? (v: number) => `${Number(v).toFixed(1)}亿` : (v: number) => (Math.abs(v) >= 1e8 ? `${(v / 1e8).toFixed(1)}亿` : `${(v / 1e4).toFixed(0)}万`),
      },
    },
    series: [
      {
        type: 'bar',
        data: values.map((v) => ({ value: v, itemStyle: { color: v >= mean60 ? 'rgba(22,119,255,0.55)' : 'rgba(22,119,255,0.28)' } })),
        markLine: {
          silent: true,
          symbol: 'none',
          data: [
            { yAxis: mean60, lineStyle: { color: MUTED, type: 'dashed' } },
            { yAxis: mean5, lineStyle: { color: DEA, type: 'solid' } },
          ],
        },
      },
    ],
  } as EChartsOption;
}

/** ETF 份额线: 高亮最近 5 日。 */
export function buildSharesOption(meta: FactorMeta, shares: SharesPoint[]): EChartsOption {
  const points = shares.filter((p) => Number.isFinite(p.shares_yi)).slice(-60);
  if (points.length < 5) return emptyChart('无份额数据');
  const dates = points.map((p) => p.date);
  const values = points.map((p) => p.shares_yi);
  return {
    animation: false,
    tooltip: { trigger: 'axis' },
    grid: { left: 46, right: 10, top: 10, bottom: 22 },
    xAxis: { type: 'category', data: dates, boundaryGap: false, axisLabel: { fontSize: 8, hideOverlap: true } },
    yAxis: { scale: true, splitNumber: 1, axisLabel: { fontSize: 8, formatter: (v: number) => Number(v).toFixed(1) } },
    series: [
      {
        type: 'line',
        data: values,
        showSymbol: false,
        lineStyle: { width: 1.5, color: meta.key === 'flow_z_60' ? MARK : MUTED },
        areaStyle: { color: meta.key === 'flow_z_60' ? 'rgba(22,119,255,0.10)' : 'rgba(140,140,140,0.06)' },
        markArea: {
          silent: true,
          data: [[{ xAxis: dates[dates.length - 5], itemStyle: { color: 'rgba(250,140,22,0.12)' } }, { xAxis: dates[dates.length - 1], label: { show: true, formatter: '近5日', position: 'insideTop', color: DEA, fontSize: 8 } }]],
        },
      },
    ],
  } as EChartsOption;
}

/** MACD: 柱体 + DIF/DEA; 双轴让柱体和线都看得清, 标最近穿轴。 */
export function buildMacdOption(meta: FactorMeta, bars: KlineBar[], compact = false): EChartsOption {
  const valid = validBars(bars).slice(-60);
  if (valid.length < 2) return emptyChart();
  const dates = valid.map((b) => b.date);
  const hist = valid.map((b) => b.hist);
  const dif = valid.map((b) => b.dif);
  const dea = valid.map((b) => b.dea);
  let cross: string | null = null;
  for (let i = valid.length - 1; i > 0; i -= 1) {
    const a = (valid[i].dif ?? 0) - (valid[i].dea ?? 0);
    const b = (valid[i - 1].dif ?? 0) - (valid[i - 1].dea ?? 0);
    if (a === 0 || b === 0) continue;
    if (Math.sign(a) !== Math.sign(b)) {
      cross = valid[i].date;
      break;
    }
  }
  const markLines: Record<string, unknown>[] = [
    { yAxis: 0, lineStyle: { color: '#bfbfbf', type: 'dashed' }, label: { show: false } },
  ];
  if ((meta.key === 'hist_norm' || meta.key === 'zero_cross_age') && cross) {
    markLines.push({ xAxis: cross, lineStyle: { color: MARK, type: 'dashed' }, label: { formatter: '穿轴', color: MARK, fontSize: 8 } });
  }
  return {
    animation: false,
    tooltip: { trigger: 'axis' },
    legend: compact
      ? undefined
      : { data: ['MACD柱', 'DIF', 'DEA'], top: 2, left: 0, itemWidth: 8, itemHeight: 8, textStyle: { fontSize: 9 } },
    grid: { left: 42, right: compact ? 8 : 40, top: compact ? 10 : 26, bottom: 22 },
    xAxis: { type: 'category', data: dates, axisLabel: { fontSize: 8, hideOverlap: true } },
    yAxis: [
      { scale: true, splitNumber: 1, axisLabel: { fontSize: 8, formatter: (v: number) => Number(v).toFixed(2) } },
      { scale: true, splitNumber: 1, axisLabel: { show: !compact, fontSize: 8, formatter: (v: number) => Number(v).toFixed(2) }, splitLine: { show: false } },
    ],
    series: [
      {
        type: 'bar',
        name: 'MACD柱',
        data: hist.map((v) => ({ value: v, itemStyle: { color: (v ?? 0) >= 0 ? UP : DOWN } })),
        barWidth: '62%',
        markLine: { silent: true, symbol: 'none', data: markLines },
      },
      { type: 'line', name: 'DIF', yAxisIndex: 1, data: dif, showSymbol: false, lineStyle: { width: 1.2, color: DIF } },
      { type: 'line', name: 'DEA', yAxisIndex: 1, data: dea, showSymbol: false, lineStyle: { width: 1.2, color: DEA } },
    ],
    graphic: compact
      ? undefined
      : [
          {
            type: 'text',
            right: 6,
            top: 4,
            style: { text: cross ? `最近穿轴 ${cross}` : '60 根内未穿轴', fontSize: 9, fill: cross ? MARK : MUTED },
          },
        ],
  } as EChartsOption;
}

/** 20 日滚动年化波动率: vol20 因子的主图。 */
export function buildVolatilityOption(bars: KlineBar[]): EChartsOption {
  const valid = validBars(bars);
  if (valid.length < 22) return emptyChart();
  const shown = valid.slice(-90);
  const closes = shown.map((b) => b.close as number);
  const dates = shown.map((b) => b.date);
  const vols = closes.map((_, i) => {
    if (i < 20) return null;
    const rets: number[] = [];
    for (let j = i - 19; j <= i; j += 1) rets.push(closes[j] / closes[j - 1] - 1);
    const mean = rets.reduce((a, b) => a + b, 0) / rets.length;
    const sd = Math.sqrt(rets.reduce((a, b) => a + (b - mean) ** 2, 0) / rets.length);
    return sd * Math.sqrt(252);
  });
  const latest = [...vols].reverse().find((v): v is number => v != null) ?? null;
  return {
    animation: false,
    tooltip: { trigger: 'axis', valueFormatter: (v) => `${(Number(v) * 100).toFixed(1)}%` },
    grid: { left: 46, right: 18, top: 18, bottom: 30 },
    xAxis: { type: 'category', data: dates, axisLabel: { fontSize: 9, hideOverlap: true } },
    yAxis: {
      min: 0,
      max: 0.5,
      interval: 0.1,
      name: '年化波动率',
      nameTextStyle: { fontSize: 9, color: MUTED },
      axisLabel: { fontSize: 9, formatter: (v: number) => `${(v * 100).toFixed(0)}%` },
    },
    series: [
      {
        type: 'line',
        name: '20日年化波动',
        data: vols,
        showSymbol: false,
        lineStyle: { width: 1.8, color: MARK },
        areaStyle: { color: 'rgba(22,119,255,0.10)' },
        markLine: {
          silent: true,
          symbol: 'none',
          data: [
            { yAxis: 0.45, lineStyle: { color: DOWN, type: 'dashed' }, label: { formatter: '45% 高位阈值', color: DOWN, fontSize: 9, position: 'insideEndTop' } },
          ],
        },
        markPoint: latest == null ? undefined : {
          symbol: 'circle',
          symbolSize: 7,
          itemStyle: { color: MARK },
          label: { formatter: `${(latest * 100).toFixed(1)}%`, color: MARK, fontSize: 9, position: 'top' },
          data: [{ coord: [dates[vols.lastIndexOf(latest)], latest] }],
        },
      },
    ],
  } as EChartsOption;
}
