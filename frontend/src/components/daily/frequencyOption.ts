import type { EChartsOption } from 'echarts';

export interface FrequencyPoint {
  date: string;
  daily: number;
  weekly: number;
}

export interface FrequencySummary {
  days: number;
  dailyCumulative: number | null;
  dailyMaxDrawdown: number | null;
  weeklyCumulative: number | null;
  weeklyMaxDrawdown: number | null;
}

function maxDrawdown(values: number[]): number | null {
  let peak: number | null = null;
  let worst = 0;
  for (const v of values) {
    peak = peak == null ? v : Math.max(peak, v);
    worst = Math.min(worst, v / peak - 1);
  }
  return values.length ? worst : null;
}

export function summarizeFrequency(points: FrequencyPoint[]): FrequencySummary {
  if (points.length === 0) {
    return { days: 0, dailyCumulative: null, dailyMaxDrawdown: null, weeklyCumulative: null, weeklyMaxDrawdown: null };
  }
  const base = points[0];
  const daily = points.map((p) => p.daily / base.daily);
  const weekly = points.map((p) => p.weekly / base.weekly);
  return {
    days: points.length,
    dailyCumulative: daily[daily.length - 1] - 1,
    dailyMaxDrawdown: maxDrawdown(daily),
    weeklyCumulative: weekly[weekly.length - 1] - 1,
    weeklyMaxDrawdown: maxDrawdown(weekly),
  };
}

/** 日频调仓 vs 周频调仓: 两条累计净值线; 周频用虚线/蓝色, 日频用实线/红色。 */
export function buildFrequencyOption(points: FrequencyPoint[]): EChartsOption {
  if (points.length === 0) return {} as EChartsOption;
  const base = points[0];
  const dates = points.map((p) => p.date.slice(0, 10));
  const daily = points.map((p) => Number(((p.daily / base.daily - 1) * 100).toFixed(2)));
  const weekly = points.map((p) => Number(((p.weekly / base.weekly - 1) * 100).toFixed(2)));
  return {
    animation: false,
    tooltip: {
      trigger: 'axis',
      valueFormatter: (v) => `${Number(v).toFixed(2)}%`,
    },
    legend: { top: 0, data: ['日频调仓（次日开盘）', '周频调仓（5日节点）'] },
    grid: { left: 56, right: 24, top: 36, bottom: 46 },
    xAxis: { type: 'category', data: dates, axisLabel: { color: '#8c8c8c' } },
    yAxis: { type: 'value', axisLabel: { formatter: '{value}%', color: '#8c8c8c' }, splitLine: { lineStyle: { color: '#f0f0f0' } } },
    dataZoom: [
      { type: 'inside', xAxisIndex: 0 },
      { type: 'slider', xAxisIndex: 0, height: 16, bottom: 2 },
    ],
    series: [
      {
        name: '日频调仓（次日开盘）',
        type: 'line',
        showSymbol: false,
        data: daily,
        lineStyle: { width: 2, color: '#cf1322' },
        itemStyle: { color: '#cf1322' },
      },
      {
        name: '周频调仓（5日节点）',
        type: 'line',
        showSymbol: false,
        data: weekly,
        lineStyle: { width: 2, color: '#1677ff', type: 'dashed' },
        itemStyle: { color: '#1677ff' },
      },
    ],
  } as EChartsOption;
}
