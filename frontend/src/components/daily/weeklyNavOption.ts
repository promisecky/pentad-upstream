import type { EChartsOption } from 'echarts';
import type { DailyWindow } from './window';

export type Sampling = 'daily' | 'node';
export type GateMode = 'off' | 'on' | 'compare';

export interface GateStats {
  cumulative: number | null;
  maxDrawdown: number | null;
}

export interface WeeklyNavSummary {
  days: number;
  nodes: number;
  off: GateStats;
  on: GateStats;
  samples: number;
  gate: GateMode;
}

export function maxDrawdownNav(values: number[]): number | null {
  if (values.length === 0) return null;
  // 累计收益必须换算成净值再算回撤: (1+v)/peak-1, 不能直接用 v 相除。
  let peak = 1 + values[0];
  let worst = 0;
  for (const v of values) {
    const nav = 1 + v;
    peak = Math.max(peak, nav);
    worst = Math.min(worst, nav / peak - 1);
  }
  return worst;
}

function sampleValues(window: DailyWindow, key: 'core' | 'gated' | 'hs300', sampling: Sampling): Array<number | null> {
  return window.points.map((p) => (sampling === 'node' && !p.node ? null : p[key]));
}

function lastValue(values: Array<number | null>): number | null {
  for (let i = values.length - 1; i >= 0; i -= 1) {
    if (values[i] != null) return values[i];
  }
  return null;
}

function validValues(values: Array<number | null>): number[] {
  return values.filter((v): v is number => v != null);
}

export function summarizeWeeklyNav(
  window: DailyWindow,
  sampling: Sampling,
  gate: GateMode,
): WeeklyNavSummary {
  const off = sampleValues(window, 'core', sampling);
  const on = sampleValues(window, 'gated', sampling);
  return {
    days: window.points.length,
    nodes: window.points.filter((p) => p.node).length,
    samples: sampling === 'node' ? window.points.filter((p) => p.node).length : window.points.length,
    off: {
      cumulative: lastValue(off),
      maxDrawdown: maxDrawdownNav(validValues(off)),
    },
    on: {
      cumulative: lastValue(on),
      maxDrawdown: maxDrawdownNav(validValues(on)),
    },
    gate,
  };
}

export function summarizeDailyBars(
  window: DailyWindow,
): { offMean: number | null; onMean: number | null; offHit: number | null; onHit: number | null; samples: number } {
  const mean = (values: Array<number | null>): number | null => {
    const valid = validValues(values);
    return valid.length ? valid.reduce((a, b) => a + b, 0) / valid.length : null;
  };
  const hit = (values: Array<number | null>): number | null => {
    const valid = validValues(values);
    return valid.length ? valid.filter((v) => v > 0).length / valid.length : null;
  };
  return {
    offMean: mean(window.daily.core),
    onMean: mean(window.daily.gated),
    offHit: hit(window.daily.core),
    onHit: hit(window.daily.gated),
    samples: window.points.length,
  };
}

interface TooltipParam {
  marker: string;
  seriesName: string;
  value: unknown;
  dataIndex: number;
  axisValue: string;
}

function pctText(value: unknown): string {
  return typeof value === 'number' ? `${value.toFixed(2)}%` : '—';
}

function buildSeries(
  name: string,
  key: 'core' | 'gated' | 'hs300',
  color: string,
  window: DailyWindow,
  sampling: Sampling,
  gate: GateMode,
): Record<string, unknown> {
  return {
    name,
    type: 'line',
    showSymbol: sampling === 'node',
    symbol: 'circle',
    symbolSize: sampling === 'node' ? 3 : 0,
    connectNulls: sampling === 'node',
    data: sampleValues(window, key, sampling).map((v) => (v == null ? null : Number((v * 100).toFixed(2)))),
    lineStyle: { width: key === 'hs300' ? 1.5 : 2, color, type: sampling === 'node' ? 'dashed' : 'solid' },
    itemStyle: { color },
    z: key === 'hs300' ? 1 : 2,
    gate,
  };
}

/**
 * 周度调仓累计净值。三个维度互斥? 不: sampling(日/节点) 与 gate(关/开/对照) 自由组合。
 * gate=compare 时同时画关闭/开启两条线; 节点采样只在这些日期的节点上取值, 中间留空。
 */
export function buildWeeklyNavOption(window: DailyWindow, sampling: Sampling, gate: GateMode): EChartsOption {
  const labelSuffix = sampling === 'node' ? '·仅调仓日' : '·日净值';
  const series: Record<string, unknown>[] = [];
  if (gate === 'off' || gate === 'compare') {
    series.push(buildSeries(`年线关闭${labelSuffix}`, 'core', '#cf1322', window, sampling, gate));
  }
  if (gate === 'on' || gate === 'compare') {
    series.push(buildSeries(`年线开启${labelSuffix}`, 'gated', '#1677ff', window, sampling, gate));
  }
  series.push(buildSeries('沪深300', 'hs300', '#722ed1', window, sampling, gate));
  return {
    animation: false,
    tooltip: {
      trigger: 'axis',
      formatter: (raw: unknown): string => {
        const params = raw as TooltipParam[];
        const first = params[0];
        if (!first) return '';
        const rows = params.map((p) => `${p.marker}${p.seriesName}&nbsp;&nbsp;累计 <b>${pctText(p.value)}</b>`).join('<br/>');
        return `<b>${first.axisValue}</b><br/>${rows}`;
      },
    },
    legend: { top: 0 },
    grid: { left: 56, right: 24, top: 40, bottom: 48 },
    xAxis: { type: 'category', data: window.points.map((p) => p.signal_date), axisLabel: { color: '#8c8c8c' } },
    yAxis: { type: 'value', axisLabel: { formatter: '{value}%', color: '#8c8c8c' }, splitLine: { lineStyle: { color: '#f0f0f0' } } },
    dataZoom: [{ type: 'inside' }, { type: 'slider', height: 18, bottom: 8 }],
    series,
  } as EChartsOption;
}
