import type { EChartsOption } from 'echarts';
import type { DailyWindow } from './window';

export interface WeeklyNavSummary {
  days: number;
  nodes: number;
  dailyCumulative: number | null;
  dailyMaxDrawdown: number | null;
  weeklyCumulative: number | null;
  weeklyMaxDrawdown: number | null;
}

function maxDrawdown(values: number[]): number | null {
  if (values.length === 0) return null;
  let peak = values[0];
  let worst = 0;
  for (const v of values) {
    peak = Math.max(peak, v);
    worst = Math.min(worst, v / peak - 1);
  }
  return worst;
}

export function summarizeWeeklyNav(window: DailyWindow): WeeklyNavSummary {
  const core = window.points.map((p) => p.core).filter((v): v is number => v != null);
  const nodes = window.points.filter((p) => p.node && p.core != null).map((p) => p.core as number);
  return {
    days: window.points.length,
    nodes: nodes.length,
    dailyCumulative: core.length ? core[core.length - 1] : null,
    dailyMaxDrawdown: maxDrawdown(core),
    weeklyCumulative: nodes.length ? nodes[nodes.length - 1] : null,
    weeklyMaxDrawdown: maxDrawdown(nodes),
  };
}

/**
 * 周度调仓的两种看法:
 * - 日净值: 周度持仓每天 mark-to-market;
 * - 节点净值: 只在 5 日换仓节点取值, 中间日期留 null, 线连接但不再展示日内波动。
 */
export function buildWeeklyNavOption(window: DailyWindow): EChartsOption {
  const dates = window.points.map((p) => p.signal_date);
  const daily = window.points.map((p) => (p.core == null ? null : Number((p.core * 100).toFixed(2))));
  const weekly = window.points.map((p) => (p.node && p.core != null ? Number((p.core * 100).toFixed(2)) : null));
  return {
    animation: false,
    tooltip: {
      trigger: 'axis',
      valueFormatter: (v) => (v == null ? '—' : `${Number(v).toFixed(2)}%`),
    },
    legend: { top: 0, data: ['周度调仓·日净值', '周度调仓·仅调仓日'] },
    grid: { left: 56, right: 24, top: 36, bottom: 46 },
    xAxis: { type: 'category', data: dates, axisLabel: { color: '#8c8c8c' } },
    yAxis: { type: 'value', axisLabel: { formatter: '{value}%', color: '#8c8c8c' }, splitLine: { lineStyle: { color: '#f0f0f0' } } },
    dataZoom: [
      { type: 'inside', xAxisIndex: 0 },
      { type: 'slider', xAxisIndex: 0, height: 16, bottom: 2 },
    ],
    series: [
      {
        name: '周度调仓·日净值',
        type: 'line',
        showSymbol: false,
        data: daily,
        lineStyle: { width: 2, color: '#cf1322' },
        itemStyle: { color: '#cf1322' },
      },
      {
        name: '周度调仓·仅调仓日',
        type: 'line',
        showSymbol: true,
        symbol: 'circle',
        symbolSize: 3,
        connectNulls: true,
        data: weekly,
        lineStyle: { width: 2, color: '#1677ff', type: 'dashed' },
        itemStyle: { color: '#1677ff' },
      },
    ],
  } as EChartsOption;
}
