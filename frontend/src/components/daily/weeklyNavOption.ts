import type { EChartsOption } from 'echarts';
import type { DefenseHistoryPoint } from '../../api/types';
import type { DailyWindow } from './window';

export type Sampling = 'daily' | 'node';
export type GateMode = 'off' | 'on' | 'compare';
export interface StrategyHoldingPoint {
  code: string;
  name: string | null;
  entry_date: string;
  weight: number;
}

export interface StrategyNodePoint {
  date: string;
  gate: boolean;
  risk: boolean;
  defense_active?: boolean;
  trigger?: string | null;
  core: StrategyHoldingPoint[];
  gated: StrategyHoldingPoint[];
  defense: StrategyHoldingPoint[];
}

export interface DefenseCurvePoint {
  date: string;
  nav: number;
}

export interface StrategyEventPoint {
  date: string;
  event_type: string;
}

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

function sampleValues(points: DailyWindow['points'], key: 'core' | 'gated' | 'hs300'): Array<number | null> {
  return points.map((p) => p[key]);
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
  const points = sampling === 'node' ? window.points.filter((p) => p.node) : window.points;
  const off = sampleValues(points, 'core');
  const on = sampleValues(points, 'gated');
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

export type GateRange = [{ xAxis: string; itemStyle: { color: string } }, { xAxis: string }];

/** 年线下方区间: 仅 gate=below 着色; 未热身(null)不着色, 避免误导。 */
export function gateOffRanges(window: DailyWindow): GateRange[] {
  const points = window.points;
  const ranges: GateRange[] = [];
  let i = 0;
  while (i < points.length) {
    if (points[i].gate !== 'below') {
      i += 1;
      continue;
    }
    let end = i;
    while (end + 1 < points.length && points[end + 1].gate === 'below') end += 1;
    const next = points[Math.min(end + 1, points.length - 1)];
    if (next.signal_date !== points[i].signal_date) {
      ranges.push([
        { xAxis: points[i].signal_date, itemStyle: { color: 'rgba(207, 19, 34, 0.06)' } },
        { xAxis: next.signal_date },
      ]);
    } else {
      ranges.push([
        { xAxis: points[i].signal_date, itemStyle: { color: 'rgba(207, 19, 34, 0.06)' } },
        { xAxis: points[i].signal_date },
      ]);
    }
    i = end + 1;
  }
  return ranges;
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

function drawdownData(points: DailyWindow['points'], key: 'core' | 'gated' | 'hs300'): Array<number | null> {
  let peak: number | null = null;
  return sampleValues(points, key).map((v) => {
    if (v == null) return null;
    const nav = 1 + v;
    peak = peak == null ? nav : Math.max(peak, nav);
    return Number(((nav / peak - 1) * 100).toFixed(2));
  });
}

function buildSeries(
  name: string,
  key: 'core' | 'gated' | 'hs300',
  color: string,
  points: DailyWindow['points'],
  sampling: Sampling,
  gridIndex: 0 | 1,
): Record<string, unknown> {
  const isDrawdown = gridIndex === 1;
  return {
    name,
    type: 'line',
    xAxisIndex: gridIndex,
    yAxisIndex: gridIndex,
    showSymbol: sampling === 'node',
    symbol: 'circle',
    symbolSize: sampling === 'node' ? 3 : 0,
    connectNulls: false,
    data: (isDrawdown ? drawdownData(points, key) : sampleValues(points, key).map((v) => (v == null ? null : Number((v * 100).toFixed(2))))),
    lineStyle: { width: key === 'hs300' ? 1.5 : 2, color, type: sampling === 'node' ? 'dashed' : 'solid' },
    itemStyle: { color },
    z: key === 'hs300' ? 1 : 2,
  };
}

/** 节点视图的 MA250 背景: 以节点为 x 轴, 检查两个节点之间是否有任意日线下穿。 */
function gateOffRangesWeekly(window: DailyWindow): GateRange[] {
  const nodes = window.points.filter((p) => p.node);
  const ranges: GateRange[] = [];
  for (let i = 0; i + 1 < nodes.length; i += 1) {
    const start = nodes[i].signal_date;
    const end = nodes[i + 1].signal_date;
    const segment = window.points.filter((p) => p.signal_date > start && p.signal_date <= end);
    if (nodes[i].gate === 'below' || segment.some((p) => p.gate === 'below')) {
      ranges.push([
        { xAxis: start, itemStyle: { color: 'rgba(207, 19, 34, 0.06)' } },
        { xAxis: end },
      ]);
    }
  }
  return ranges;
}

function latestStrategyNode(nodes: StrategyNodePoint[], date: string): StrategyNodePoint | undefined {
  let out: StrategyNodePoint | undefined;
  for (const node of nodes) {
    if (node.date <= date) out = node;
    else break;
  }
  return out;
}

function strategyHoldingRows(title: string, holdings: StrategyHoldingPoint[], empty: string): string {
  if (holdings.length === 0) {
    return `<div style="margin-top:5px;color:var(--pentad-muted)">${title}：${empty}</div>`;
  }
  const rows = holdings
    .slice()
    .sort((a, b) => b.weight - a.weight)
    .map((h) => `<div style="line-height:18px;margin-left:10px">${h.code} ${h.name ?? ''} · ${(h.weight * 100).toFixed(1)}% · 买入 ${h.entry_date}</div>`)
    .join('');
  return `<div style="margin-top:5px"><b>${title}</b>${rows}</div>`;
}

function defenseRanges(points: DailyWindow['points'], history: DefenseHistoryPoint[]): GateRange[] {
  if (history.length === 0) return [];
  const risk = new Map(history.map((p) => [p.date, p.active ?? p.risk]));
  const ranges: GateRange[] = [];
  let i = 0;
  while (i < points.length) {
    if (!risk.get(points[i].signal_date)) {
      i += 1;
      continue;
    }
    let end = i;
    while (end + 1 < points.length && risk.get(points[end + 1].signal_date)) end += 1;
    const next = points[Math.min(end + 1, points.length - 1)];
    if (next.signal_date !== points[i].signal_date) {
      ranges.push([
        { xAxis: points[i].signal_date, itemStyle: { color: 'rgba(22, 119, 255, 0.07)' } },
        { xAxis: next.signal_date },
      ]);
    }
    i = end + 1;
  }
  return ranges;
}

function defenseDrawdown(points: DailyWindow['points'], curve: DefenseCurvePoint[]): Array<number | null> {
  if (curve.length === 0) return points.map(() => null);
  const nav = new Map(curve.map((p) => [p.date.slice(0, 10), p.nav]));
  let peak = -Infinity;
  return points.map((p) => {
    const v = nav.get(p.signal_date);
    if (v == null) return null;
    peak = Math.max(peak, v);
    return Number(((v / peak - 1) * 100).toFixed(2));
  });
}

function defenseEventsMarkLine(points: DailyWindow['points'], events: StrategyEventPoint[]) {
  const dates = new Set(points.map((p) => p.signal_date));
  return events
    .filter((e) => dates.has(e.date.slice(0, 10)))
    .map((e) => ({
      xAxis: e.date.slice(0, 10),
      label: { formatter: e.event_type === 'defense_trigger' ? '触发' : '恢复', color: e.event_type === 'defense_trigger' ? '#fa8c16' : '#1677ff', fontSize: 10 },
      lineStyle: { color: e.event_type === 'defense_trigger' ? '#fa8c16' : '#1677ff', type: 'dashed', width: 1 },
    }));
}

function defenseLine(
  points: DailyWindow['points'],
  curve: DefenseCurvePoint[],
): Array<number | null> {
  if (curve.length === 0) return points.map(() => null);
  const nav = new Map(curve.map((p) => [p.date.slice(0, 10), p.nav]));
  const first = points.find((p) => nav.has(p.signal_date));
  const base = first ? nav.get(first.signal_date) : null;
  if (!base) return points.map(() => null);
  return points.map((p) => {
    const v = nav.get(p.signal_date);
    return v == null ? null : Number(((v / base - 1) * 100).toFixed(2));
  });
}

/**
 * 周度调仓累计净值 + 回撤。sampling 与 gate 自由组合。
 * sampling=node 时 x 轴直接只保留调仓日, 不保留非调仓日 category。
 * 上格累计净值, 下格回撤; 背景为 MA250 下方区间。
 */
export function buildWeeklyNavOption(
  window: DailyWindow,
  sampling: Sampling,
  gate: GateMode,
  defenseHistory: DefenseHistoryPoint[] = [],
  defenseCurve: DefenseCurvePoint[] = [],
  strategyNodes: StrategyNodePoint[] = [],
  events: StrategyEventPoint[] = [],
  selectedStrategy: 'core' | 'gated' | 'defense' = 'core',
): EChartsOption {
  const points = sampling === 'node' ? window.points.filter((p) => p.node) : window.points;
  if (points.length === 0) return {} as EChartsOption;
  const labelSuffix = sampling === 'node' ? '·仅调仓日' : '·日净值';
  const configs: Array<{ label: string; key: 'core' | 'gated' | 'hs300'; color: string }> = [];
  if (gate === 'off' || gate === 'compare') configs.push({ label: `年线关闭${labelSuffix}`, key: 'core', color: '#cf1322' });
  if (gate === 'on' || gate === 'compare') configs.push({ label: `年线开启${labelSuffix}`, key: 'gated', color: '#1677ff' });
  configs.push({ label: '沪深300', key: 'hs300', color: '#722ed1' });

  const ranges = sampling === 'node' ? gateOffRangesWeekly(window) : gateOffRanges(window);
  const defenseValues = defenseLine(points, defenseCurve);
  const defenseDd = defenseDrawdown(points, defenseCurve);
  // tooltip 每次 hover 只查表, 不重新遍历序列; O(1) 取累计/回撤。
  const tooltipValues = new Map(
    configs.map((c) => [c.label, { cum: sampleValues(points, c.key), dd: drawdownData(points, c.key) }]),
  );
  const series: Record<string, unknown>[] = [];
  // 两个 grid 各放一个背景层; 图例只显示累计线, 不显示背景。
  for (const gridIndex of [0, 1] as const) {
    series.push({
      name: `MA250下方${gridIndex}`,
      type: 'line',
      xAxisIndex: gridIndex,
      yAxisIndex: gridIndex,
      data: [],
      silent: true,
      z: 0,
      symbol: 'none',
      lineStyle: { width: 0 },
      markArea: {
        silent: true,
        itemStyle: { color: 'rgba(207, 19, 34, 0.06)' },
        data: ranges,
      },
    });
  }
  const defRanges = defenseRanges(points, defenseHistory);
  if (defRanges.length > 0) {
    for (const gridIndex of [0, 1] as const) {
      series.push({
        name: `动态防御${gridIndex}`,
        type: 'line',
        xAxisIndex: gridIndex,
        yAxisIndex: gridIndex,
        data: [],
        silent: true,
        z: 0,
        symbol: 'none',
        lineStyle: { width: 0 },
        markArea: {
          silent: true,
          itemStyle: { color: 'rgba(22, 119, 255, 0.07)' },
          data: defRanges,
        },
      });
    }
  }
  for (const c of configs) {
    series.push(buildSeries(c.label, c.key, c.color, points, sampling, 0));
    series.push(buildSeries(`${c.label}·回撤`, c.key, c.color, points, sampling, 1));
  }
  if (defenseCurve.length > 0) {
    series.push({
      name: '策略+防御（40/60）',
      type: 'line',
      xAxisIndex: 0,
      yAxisIndex: 0,
      showSymbol: sampling === 'node',
      symbol: 'circle',
      symbolSize: sampling === 'node' ? 3 : 0,
      connectNulls: false,
      data: defenseValues,
      lineStyle: { width: 2, color: '#fa8c16', type: sampling === 'node' ? 'dashed' : 'solid' },
      itemStyle: { color: '#fa8c16' },
      z: 2,
      markLine: { silent: true, symbol: 'none', data: defenseEventsMarkLine(points, events) },
    });
    series.push({
      name: '策略+防御（40/60）·回撤',
      type: 'line',
      xAxisIndex: 1,
      yAxisIndex: 1,
      showSymbol: false,
      connectNulls: false,
      data: defenseDd,
      lineStyle: { width: 1.5, color: '#fa8c16' },
      itemStyle: { color: '#fa8c16' },
      z: 2,
    });
  }
  const legendNames = [...configs.map((c) => c.label), ...(defenseCurve.length > 0 ? ['策略+防御（40/60）', '策略+防御（40/60）·回撤'] : [])];
  return {
    animation: false,
    axisPointer: {
      link: [{ xAxisIndex: 'all' }],
      label: { backgroundColor: '#6e7079' },
    },
    tooltip: {
      trigger: 'axis',
      transitionDuration: 0,
      confine: true,
      extraCssText: 'max-width:520px;white-space:normal;',
      formatter: (raw: unknown): string => {
        const params = raw as TooltipParam[];
        const first = params[0];
        if (!first) return '';
        const index = first.dataIndex;
        const point = points[index];
        const gateText =
          gate === 'off'
            ? '年线关闭'
            : gate === 'compare'
              ? point?.gate === 'below'
                ? '年线下方（开启空仓 / 关闭持有）'
                : point?.gate === 'above'
                  ? '年线上方（两条均开仓）'
                  : '年线未热身（两条均空仓）'
              : point?.gate === 'below'
                ? '年线下方（空仓）'
                : point?.gate === 'above'
                  ? '年线上方（开仓）'
                  : '年线未热身（空仓）';
        const rows = configs.map((c) => {
          const values = tooltipValues.get(c.label);
          const cum = values?.cum[index] ?? null;
          const dd = values?.dd[index] ?? null;
          return (
            `<div style="line-height:19px"><span style="color:${c.color}">●</span> ${c.label}` +
            `&nbsp;&nbsp;累计 <b>${pctText(cum == null ? null : cum * 100)}</b>` +
            ` · 回撤 <b>${pctText(dd)}</b></div>`
          );
        }).join('') + (
          defenseCurve.length > 0 && defenseValues[index] != null
            ? `<div style="line-height:19px"><span style="color:var(--pentad-amber)">●</span> 策略+防御（40/60）&nbsp;&nbsp;累计 <b>${pctText(defenseValues[index])}</b> · 回撤 <b>${pctText(defenseDd[index])}</b></div>`
            : ''
        );
        const strategyNode = strategyNodes.length > 0 ? latestStrategyNode(strategyNodes, point?.signal_date ?? first.axisValue) : undefined;
        const selectedTitle = selectedStrategy === 'core' ? '原始策略持仓' : selectedStrategy === 'gated' ? '年线限制' : '策略+防御持仓';
        const selectedBlock = strategyNode
          ? selectedStrategy === 'gated'
            ? `<div style="margin-top:5px;color:var(--pentad-muted)">年线限制：${strategyNode.gate ? '开仓（沿用原始策略）' : '空仓'}</div>`
            : selectedStrategy === 'defense'
              ? strategyNode.defense_active ?? strategyNode.risk
                ? strategyHoldingRows(selectedTitle, strategyNode.defense, '空仓')
                : '<div style="margin-top:5px;color:var(--pentad-muted)">防御策略：正常（沿用原始策略）</div>'
              : strategyHoldingRows(selectedTitle, strategyNode.core, '空仓')
          : '';
        return `<b>日期：${first.axisValue}</b> <span style="color:var(--pentad-muted)">${gateText}</span>${rows}${selectedBlock}`;
      },
    },
    legend: { top: 0, data: legendNames },
    grid: [
      { left: 56, right: 24, top: 40, height: '54%' },
      { left: 56, right: 24, top: '74%', height: '14%' },
    ],
    xAxis: [
      {
        type: 'category',
        gridIndex: 0,
        data: points.map((p) => p.signal_date),
        axisLabel: { color: '#8c8c8c', hideOverlap: true },
        axisTick: { show: true },
      },
      {
        type: 'category',
        gridIndex: 1,
        data: points.map((p) => p.signal_date),
        axisLabel: { show: false },
        axisTick: { show: false },
        axisLine: { lineStyle: { color: '#d9d9d9' } },
      },
    ],
    yAxis: [
      { type: 'value', gridIndex: 0, axisLabel: { formatter: '{value}%', color: '#8c8c8c' }, splitLine: { lineStyle: { color: '#f0f0f0' } } },
      { type: 'value', gridIndex: 1, name: '回撤', nameTextStyle: { color: '#8c8c8c', fontSize: 11 }, axisLabel: { formatter: '{value}%', color: '#8c8c8c' }, splitLine: { lineStyle: { color: '#f5f5f5' } } },
    ],
    dataZoom: [
      { type: 'inside', xAxisIndex: [0, 1] },
      { type: 'slider', xAxisIndex: [0, 1], height: 18, bottom: 8 },
    ],
    series,
  } as EChartsOption;
}
