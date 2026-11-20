import type { EChartsOption } from 'echarts';
import type { KlineBar, SharesPoint } from '../../api/types';
import type { FactorChart } from './factorMeta';

const UP = '#f5222d';
const DOWN = '#52c41a';
const DIF = '#1677ff';
const DEA = '#fa8c16';
const MUTED = '#8c8c8c';
const MARK = '#1677ff';

function emptyChart(text = '数据不足'): EChartsOption {
  return {
    title: { text, left: 'center', top: 'middle', textStyle: { color: MUTED, fontSize: 13, fontWeight: 'normal' } },
  } as EChartsOption;
}

function validBars(bars: KlineBar[]): KlineBar[] {
  return bars.filter((b) => b.open != null && b.close != null && b.high != null && b.low != null);
}

function basePriceChart(bars: KlineBar[], mode: 'price60' | 'price20' | 'price250' | 'vol20'): EChartsOption {
  const valid = validBars(bars);
  if (valid.length < 2) return emptyChart();
  const limit = mode === 'price250' ? 320 : 90;
  const shown = valid.slice(-limit);
  const dates = shown.map((b) => b.date);
  const candles = shown.map((b) => [b.open, b.close, b.low, b.high]);

  const markLines: Record<string, unknown>[] = [];
  const markAreas: unknown[] = [];
  if (mode === 'price60' && shown.length >= 60) {
    const window = shown.slice(-60);
    const high = Math.max(...window.map((b) => b.close as number));
    markLines.push({
      yAxis: high,
      lineStyle: { color: MARK, type: 'dashed', width: 1.1 },
      label: { formatter: `60日最高 ${high.toFixed(3)}`, position: 'insideEndTop', color: MARK, fontSize: 10 },
    });
    markAreas.push([
      { xAxis: window[0].date, itemStyle: { color: 'rgba(22,119,255,0.06)' } },
      { xAxis: window[window.length - 1].date, label: { show: true, formatter: '近60日窗口', position: 'insideTop', color: MARK, fontSize: 10 } },
    ]);
  }
  if (mode === 'price20' && shown.length >= 21) {
    const base = shown[shown.length - 21];
    const window = shown.slice(-20);
    markLines.push({
      yAxis: base.close,
      lineStyle: { color: MARK, type: 'dashed', width: 1.1 },
      label: { formatter: `20日前收盘 ${(base.close as number).toFixed(3)}`, position: 'insideEndTop', color: MARK, fontSize: 10 },
    });
    markAreas.push([
      { xAxis: window[0].date, itemStyle: { color: 'rgba(22,119,255,0.06)' } },
      { xAxis: window[window.length - 1].date, label: { show: true, formatter: '近20日', position: 'insideTop', color: MARK, fontSize: 10 } },
    ]);
  }
  if (mode === 'vol20' && shown.length >= 20) {
    const window = shown.slice(-20);
    markAreas.push([
      { xAxis: window[0].date, itemStyle: { color: 'rgba(22,119,255,0.08)' } },
      { xAxis: window[window.length - 1].date, label: { show: true, formatter: '近20日波动窗口', position: 'insideTop', color: MARK, fontSize: 10 } },
    ]);
  }
  if (mode === 'price250' && shown.length >= 251) {
    const base = shown[shown.length - 251];
    const window = shown.slice(-251);
    markLines.push({
      yAxis: base.close,
      lineStyle: { color: MARK, type: 'dashed', width: 1.1 },
      label: { formatter: `251根前收盘 ${(base.close as number).toFixed(3)}`, position: 'insideEndTop', color: MARK, fontSize: 10 },
    });
    markAreas.push([
      { xAxis: window[0].date, itemStyle: { color: 'rgba(22,119,255,0.04)' } },
      { xAxis: window[window.length - 1].date, label: { show: true, formatter: '近251日窗口', position: 'insideTop', color: MARK, fontSize: 10 } },
    ]);
  }

  return {
    animation: false,
    tooltip: { trigger: 'axis', axisPointer: { type: 'cross' } },
    grid: { left: 54, right: 96, top: 28, bottom: 58 },
    xAxis: { type: 'category', data: dates, boundaryGap: true, axisLabel: { fontSize: 10, hideOverlap: true } },
    yAxis: { scale: true, splitNumber: 4, axisLabel: { fontSize: 10 } },
    dataZoom: [
      { type: 'inside', xAxisIndex: 0 },
      { type: 'slider', xAxisIndex: 0, height: 14, bottom: 6 },
    ],
    series: [
      {
        type: 'candlestick',
        name: '日K',
        data: candles,
        itemStyle: { color: UP, color0: DOWN, borderColor: UP, borderColor0: DOWN },
        markLine: markLines.length ? { silent: true, symbol: 'none', data: markLines } : undefined,
        markArea: markAreas.length ? { silent: true, data: markAreas } : undefined,
        markPoint: {
          symbol: 'pin',
          symbolSize: 34,
          itemStyle: { color: MARK },
          label: { fontSize: 9, color: '#fff' },
          data: [{ type: 'max', name: '最高' }],
        },
      },
    ],
  } as EChartsOption;
}

function macdChart(bars: KlineBar[]): EChartsOption {
  const valid = validBars(bars);
  if (valid.length < 2) return emptyChart();
  const shown = valid.slice(-120);
  const dates = shown.map((b) => b.date);
  const candles = shown.map((b) => [b.open, b.close, b.low, b.high]);
  const hist = shown.map((b) => b.hist);
  const dif = shown.map((b) => b.dif);
  const dea = shown.map((b) => b.dea);

  let crossDate: string | null = null;
  const scan = shown.slice(-60);
  for (let i = scan.length - 1; i > 0; i -= 1) {
    const a = (scan[i].dif ?? 0) - (scan[i].dea ?? 0);
    const b = (scan[i - 1].dif ?? 0) - (scan[i - 1].dea ?? 0);
    if (a === 0 || b === 0) continue;
    if (Math.sign(a) !== Math.sign(b)) {
      crossDate = scan[i].date;
      break;
    }
  }

  return {
    animation: false,
    tooltip: { trigger: 'axis', axisPointer: { type: 'cross' } },
    axisPointer: { link: [{ xAxisIndex: 'all' }] },
    grid: [
      { left: 54, right: 18, top: 24, height: '44%' },
      { left: 54, right: 18, top: '58%', height: '22%' },
    ],
    xAxis: [
      { type: 'category', data: dates, boundaryGap: true, axisLabel: { show: false } },
      { type: 'category', data: dates, boundaryGap: true, gridIndex: 1, axisLabel: { fontSize: 10, hideOverlap: true } },
    ],
    yAxis: [
      { scale: true, splitNumber: 3, axisLabel: { fontSize: 10 } },
      { scale: true, splitNumber: 2, gridIndex: 1, axisLabel: { fontSize: 10 } },
    ],
    dataZoom: [
      { type: 'inside', xAxisIndex: [0, 1] },
      { type: 'slider', xAxisIndex: [0, 1], height: 14, bottom: 6 },
    ],
    series: [
      {
        type: 'candlestick',
        name: '日K',
        data: candles,
        itemStyle: { color: UP, color0: DOWN, borderColor: UP, borderColor0: DOWN },
        markLine: crossDate
          ? {
              silent: true,
              symbol: 'none',
              data: [{ xAxis: crossDate, lineStyle: { color: MARK, type: 'dashed' }, label: { formatter: '最近穿轴', color: MARK, fontSize: 10 } }],
            }
          : undefined,
      },
      {
        type: 'bar',
        name: 'MACD柱',
        xAxisIndex: 1,
        yAxisIndex: 1,
        data: hist.map((v) => ({ value: v, itemStyle: { color: (v ?? 0) >= 0 ? UP : DOWN } })),
      },
      { type: 'line', name: 'DIF', xAxisIndex: 1, yAxisIndex: 1, data: dif, showSymbol: false, lineStyle: { width: 1.2, color: DIF } },
      { type: 'line', name: 'DEA', xAxisIndex: 1, yAxisIndex: 1, data: dea, showSymbol: false, lineStyle: { width: 1.2, color: DEA } },
    ],
  } as EChartsOption;
}

function sharesKlineChart(bars: KlineBar[], points: SharesPoint[]): EChartsOption {
  const valid = validBars(bars);
  if (valid.length < 2 || points.length < 6) return emptyChart('份额数据不足');
  const shown = valid.slice(-90);
  const dates = shown.map((b) => b.date);
  const shareMap = new Map(points.map((p) => [p.date, p.shares_yi]));
  const shares = dates.map((d) => shareMap.get(d) ?? null);
  const candles = shown.map((b) => [b.open, b.close, b.low, b.high]);
  const shownShares = points.filter((p) => dates.includes(p.date)).slice(-60);

  return {
    animation: false,
    tooltip: { trigger: 'axis', axisPointer: { type: 'cross' } },
    axisPointer: { link: [{ xAxisIndex: 'all' }] },
    grid: [
      { left: 54, right: 18, top: 24, height: '44%' },
      { left: 54, right: 18, top: '58%', height: '22%' },
    ],
    xAxis: [
      { type: 'category', data: dates, boundaryGap: true, axisLabel: { show: false } },
      { type: 'category', data: dates, boundaryGap: true, gridIndex: 1, axisLabel: { fontSize: 10, hideOverlap: true } },
    ],
    yAxis: [
      { scale: true, splitNumber: 3, axisLabel: { fontSize: 10 } },
      { scale: true, splitNumber: 2, gridIndex: 1, axisLabel: { fontSize: 10, formatter: '{value} 亿' } },
    ],
    dataZoom: [
      { type: 'inside', xAxisIndex: [0, 1] },
      { type: 'slider', xAxisIndex: [0, 1], height: 14, bottom: 6 },
    ],
    series: [
      {
        type: 'candlestick',
        name: '日K',
        data: candles,
        itemStyle: { color: UP, color0: DOWN, borderColor: UP, borderColor0: DOWN },
      },
      {
        type: 'line',
        name: '份额',
        xAxisIndex: 1,
        yAxisIndex: 1,
        data: shares,
        showSymbol: false,
        connectNulls: true,
        lineStyle: { width: 1.5, color: MARK },
        areaStyle: { color: 'rgba(22,119,255,0.08)' },
        markArea: shownShares.length >= 6
          ? {
              silent: true,
              data: [
                [{ xAxis: shownShares[shownShares.length - 6].date, itemStyle: { color: 'rgba(250,140,22,0.12)' } }, { xAxis: shownShares[shownShares.length - 1].date, label: { show: true, formatter: '近5日', position: 'insideTop', color: DEA, fontSize: 10 } }],
              ],
            }
          : undefined,
      },
    ],
  } as EChartsOption;
}

function amountKlineChart(bars: KlineBar[]): EChartsOption {
  const valid = validBars(bars).filter((b) => b.volume != null).slice(-90);
  if (valid.length < 5) return emptyChart('成交额数据不足');
  const dates = valid.map((b) => b.date);
  const candles = valid.map((b) => [b.open, b.close, b.low, b.high]);
  const amounts = valid.map((b) => ((b.volume as number) * 100 * (b.close as number)) / 1e8);
  const mean5 = amounts.slice(-5).reduce((a, b) => a + b, 0) / Math.min(5, amounts.length);
  const mean60 = amounts.reduce((a, b) => a + b, 0) / amounts.length;

  return {
    animation: false,
    tooltip: { trigger: 'axis', axisPointer: { type: 'cross' } },
    axisPointer: { link: [{ xAxisIndex: 'all' }] },
    grid: [
      { left: 54, right: 54, top: 24, height: '44%' },
      { left: 54, right: 54, top: '58%', height: '22%' },
    ],
    xAxis: [
      { type: 'category', data: dates, boundaryGap: true, axisLabel: { show: false } },
      { type: 'category', data: dates, boundaryGap: true, gridIndex: 1, axisLabel: { fontSize: 10, hideOverlap: true } },
    ],
    yAxis: [
      { scale: true, splitNumber: 3, axisLabel: { fontSize: 10 } },
      { scale: true, splitNumber: 2, gridIndex: 1, axisLabel: { fontSize: 10 } },
    ],
    dataZoom: [
      { type: 'inside', xAxisIndex: [0, 1] },
      { type: 'slider', xAxisIndex: [0, 1], height: 14, bottom: 6 },
    ],
    series: [
      {
        type: 'candlestick',
        name: '日K',
        data: candles,
        itemStyle: { color: UP, color0: DOWN, borderColor: UP, borderColor0: DOWN },
      },
      {
        type: 'bar',
        name: '成交额',
        xAxisIndex: 1,
        yAxisIndex: 1,
        data: amounts,
        itemStyle: { color: 'rgba(22,119,255,0.45)' },
        markLine: {
          silent: true,
          symbol: 'none',
          data: [
            { yAxis: mean60, lineStyle: { color: MUTED, type: 'dashed' }, label: { formatter: `60日均 ${mean60.toFixed(2)}亿`, color: MUTED, fontSize: 10 } },
            { yAxis: mean5, lineStyle: { color: DEA, type: 'solid' }, label: { formatter: `5日均 ${mean5.toFixed(2)}亿`, color: DEA, fontSize: 10 } },
          ],
        },
      },
    ],
  } as EChartsOption;
}

/** 正面/负面案例用的静态 K 线: 不缩放、不联动, 只展示价格路径。 */
export function buildStaticKlineOption(bars: KlineBar[]): EChartsOption {
  const valid = validBars(bars).slice(-80);
  if (valid.length < 2) return emptyChart();
  const dates = valid.map((b) => b.date);
  const candles = valid.map((b) => [b.open, b.close, b.low, b.high]);
  return {
    animation: false,
    tooltip: { show: false },
    grid: { left: 44, right: 14, top: 14, bottom: 28 },
    xAxis: { type: 'category', data: dates, boundaryGap: true, axisLabel: { fontSize: 9, hideOverlap: true } },
    yAxis: { scale: true, splitNumber: 3, axisLabel: { fontSize: 9 } },
    series: [
      {
        type: 'candlestick',
        data: candles,
        itemStyle: { color: UP, color0: DOWN, borderColor: UP, borderColor0: DOWN },
      },
    ],
  } as EChartsOption;
}

export function buildFactorChart(kind: FactorChart, bars: KlineBar[], shares: SharesPoint[]): EChartsOption {
  if (kind === 'shares') return sharesKlineChart(bars, shares);
  if (kind === 'amount') return amountKlineChart(bars);
  if (kind === 'returns') return basePriceChart(bars, 'vol20');
  if (kind === 'macd') return macdChart(bars);
  return basePriceChart(bars, kind);
}
