import type { EChartsOption } from 'echarts';
import type { MacroBreadthEtf, MacroHistoryPoint, MacroIntradayPoint } from '../../api/types';

const UP = '#cf1322';
const DOWN = '#3f8600';
const MA = '#fa8c16';
const BREADTH = '#13c2c2';

function pct(value: number | null | undefined, digits = 2): string {
  if (value == null || !Number.isFinite(value)) return '—';
  return `${(value * 100).toFixed(digits)}%`;
}

function signedPct(value: number | null | undefined, digits = 2): string {
  if (value == null || !Number.isFinite(value)) return '—';
  return `${value > 0 ? '+' : ''}${(value * 100).toFixed(digits)}%`;
}

function num(value: number | null | undefined, digits = 2): string {
  if (value == null || !Number.isFinite(value)) return '—';
  return value.toFixed(digits);
}

/** 连续 true 的日期合并成一段 markArea。 */
type AreaRange = [{ xAxis: string; itemStyle: { color: string } }, { xAxis: string }];

function rangesFromFlags(dates: string[], flags: boolean[], color: string): AreaRange[] {
  const ranges: AreaRange[] = [];
  let index = 0;
  while (index < flags.length) {
    if (!flags[index]) {
      index += 1;
      continue;
    }
    let end = index;
    while (end + 1 < flags.length && flags[end + 1]) end += 1;
    const next = dates[Math.min(end + 1, dates.length - 1)];
    ranges.push([{ xAxis: dates[index], itemStyle: { color } }, { xAxis: next }]);
    index = end + 1;
  }
  return ranges;
}

/** 沪深300 K线 + MA250；红涨绿跌，背景淡红=MA250 上方、淡绿=下方。 */
export function buildKlineOption(history: MacroHistoryPoint[]): EChartsOption {
  const dates = history.map((row) => row.date);
  const candles = history.map((row) => [
    row.open ?? row.close ?? 0,
    row.close ?? row.open ?? 0,
    row.low ?? Math.min(row.open ?? 0, row.close ?? 0),
    row.high ?? Math.max(row.open ?? 0, row.close ?? 0),
  ]);
  const ma250 = history.map((row) => (row.ma250 == null ? null : Number(row.ma250.toFixed(2))));
  const known = history.map((row) => row.ma250 != null && row.close != null);
  const above = history.map((row, index) => known[index] && (row.close as number) >= (row.ma250 as number));
  const below = history.map((row, index) => known[index] && (row.close as number) < (row.ma250 as number));
  const waterBands = [
    // 上方=安全=淡绿；下方=危险=淡红。
    ...rangesFromFlags(dates, above, 'rgba(63,134,0,0.07)'),
    ...rangesFromFlags(dates, below, 'rgba(207,19,34,0.07)'),
  ];
  return {
    animation: false,
    legend: { data: ['沪深300', 'MA250'], top: 0, left: 8, itemWidth: 14, textStyle: { fontSize: 11 } },
    grid: { left: 48, right: 18, top: 32, bottom: 34 },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'cross' },
      confine: true,
      formatter: (params: unknown) => {
        const rows = params as Array<{ seriesName?: string; dataIndex: number }>;
        const index = rows.find((item) => item.seriesName === '沪深300')?.dataIndex ?? rows[0]?.dataIndex ?? 0;
        const row = history[index];
        if (!row) return '';
        const gap = row.close != null && row.ma250 ? row.close / row.ma250 - 1 : null;
        return [
          `<div style="font-weight:600;margin-bottom:4px">${row.date}</div>`,
          `开盘 ${num(row.open)} · 最高 ${num(row.high)} · 最低 ${num(row.low)} · 收盘 <b>${num(row.close)}</b>`,
          `MA250 ${num(row.ma250)} · 偏离 ${signedPct(gap)}`,
          `breadth60 ${pct(row.breadth60)} · ${row.risk ? '风险条件成立' : '风险条件不成立'}`,
        ].join('<br/>');
      },
    },
    xAxis: {
      type: 'category',
      data: dates,
      boundaryGap: true,
      axisLabel: { fontSize: 10, formatter: (value: string) => value.slice(0, 7), hideOverlap: true },
      axisLine: { lineStyle: { color: '#d9d9d9' } },
    },
    yAxis: {
      type: 'value',
      scale: true,
      axisLabel: { fontSize: 10 },
      splitLine: { lineStyle: { color: '#f0f0f0' } },
    },
    dataZoom: [
      { type: 'inside', start: 0, end: 100 },
      // 隐藏滑块与四象限图的滑块保持同一组件下标，connect 才能把滑块动作同步过来。
      { type: 'slider', start: 0, end: 100, show: false },
    ],
    series: [
      {
        name: '沪深300',
        type: 'candlestick',
        data: candles,
        itemStyle: { color: UP, color0: DOWN, borderColor: UP, borderColor0: DOWN },
        barMaxWidth: 8,
      },
      {
        name: 'MA250',
        type: 'line',
        data: ma250,
        showSymbol: false,
        connectNulls: true,
        lineStyle: { width: 1.5, color: MA },
        itemStyle: { color: MA },
      },
      {
        // 放在最后只为保持 seriesIndex 0 是可命中数据的 K 线；z=0 仍绘制在图层底部。
        name: 'MA250水位背景',
        type: 'line',
        data: [],
        silent: true,
        z: 0,
        symbol: 'none',
        lineStyle: { width: 0 },
        markArea: { silent: true, data: waterBands },
      },
    ],
  } as EChartsOption;
}

/** breadth60 历史 + 30% 阈值。 */
export function buildBreadthOption(history: MacroHistoryPoint[]): EChartsOption {
  const dates = history.map((row) => row.date);
  const values = history.map((row) => (row.breadth60 == null ? null : Number((row.breadth60 * 100).toFixed(2))));
  const threshold = (history.find((row) => row.threshold != null)?.threshold ?? 0.3) * 100;
  return {
    animation: false,
    grid: { left: 48, right: 18, top: 18, bottom: 30 },
    tooltip: {
      trigger: 'axis',
      confine: true,
      formatter: (params: unknown) => {
        const rows = params as Array<{ dataIndex: number; value: number | null }>;
        const index = rows[0]?.dataIndex ?? 0;
        const row = history[index];
        if (!row) return '';
        return `${row.date}<br/>breadth60 <b>${pct(row.breadth60)}</b> · 阈值 ${pct(row.threshold)}<br/>${
          row.risk ? '风险条件成立' : '风险条件不成立'
        }`;
      },
    },
    xAxis: {
      type: 'category',
      data: dates,
      axisLabel: { fontSize: 10, formatter: (value: string) => value.slice(0, 7), hideOverlap: true },
      axisLine: { lineStyle: { color: '#d9d9d9' } },
    },
    yAxis: {
      type: 'value',
      min: 0,
      max: 100,
      axisLabel: { fontSize: 10, formatter: '{value}%' },
      splitLine: { lineStyle: { color: '#f0f0f0' } },
    },
    dataZoom: [
      { type: 'inside', start: 0, end: 100 },
      // 与 K 线/四象限保持相同的滑块下标，拖动四象限滑块时三图一起缩放。
      { type: 'slider', start: 0, end: 100, show: false },
    ],
    series: [
      {
        name: 'breadth60',
        type: 'line',
        data: values,
        showSymbol: false,
        connectNulls: true,
        lineStyle: { width: 1.6, color: BREADTH },
        itemStyle: { color: BREADTH },
        areaStyle: { color: 'rgba(19,194,194,0.10)' },
        markLine: {
          silent: true,
          symbol: 'none',
          label: { position: 'insideStartTop', formatter: `阈值 ${threshold.toFixed(0)}%`, fontSize: 10, color: '#8c8c8c' },
          lineStyle: { color: '#8c8c8c', type: 'dashed', width: 1 },
          data: [{ yAxis: threshold }],
        },
        markArea: {
          silent: true,
          itemStyle: { color: 'rgba(207,19,34,0.05)' },
          data: [[{ yAxis: 0 }, { yAxis: threshold }]],
        },
      },
    ],
  };
}

/** 每日权益 ETF 上涨/下跌占比；与 breadth60 同一 MA60 有效口径。 */
export function buildUpDownOption(history: MacroHistoryPoint[]): EChartsOption {
  const dates = history.map((row) => row.date);
  const up = history.map((row) =>
    row.ret1_up_ratio == null ? null : Number((row.ret1_up_ratio * 100).toFixed(2)),
  );
  const down = history.map((row) =>
    row.ret1_down_ratio == null ? null : Number((row.ret1_down_ratio * 100).toFixed(2)),
  );
  return {
    animation: false,
    legend: { data: ['上涨占比', '下跌占比'], top: 0, left: 8, itemWidth: 14, textStyle: { fontSize: 11 } },
    grid: { left: 48, right: 18, top: 32, bottom: 34 },
    tooltip: {
      trigger: 'axis',
      confine: true,
      formatter: (params: unknown) => {
        const rows = params as Array<{ dataIndex: number }>;
        const index = rows[0]?.dataIndex ?? 0;
        const row = history[index];
        if (!row) return '';
        return [
          `<div style="font-weight:600;margin-bottom:4px">${row.date}</div>`,
          `上涨 <b>${pct(row.ret1_up_ratio)}</b>（${row.ret1_up ?? '—'} 只） · 下跌 <b>${pct(
            row.ret1_down_ratio,
          )}</b>（${row.ret1_down ?? '—'} 只）`,
          `平盘 ${pct(row.ret1_flat_ratio)}（${row.ret1_flat ?? '—'} 只） · 有效 ${row.ret1_valid ?? '—'} 只`,
          `中位涨跌 ${signedPct(row.median_ret1)}`,
        ].join('<br/>');
      },
    },
    xAxis: {
      type: 'category',
      data: dates,
      axisLabel: {
        fontSize: 10,
        formatter: (value: string) => (dates.length <= 180 ? value.slice(5) : value.slice(0, 7)),
        hideOverlap: true,
      },
      axisLine: { lineStyle: { color: '#d9d9d9' } },
    },
    yAxis: {
      type: 'value',
      min: 0,
      max: 100,
      axisLabel: { fontSize: 10, formatter: '{value}%' },
      splitLine: { lineStyle: { color: '#f0f0f0' } },
    },
    dataZoom: [
      { type: 'inside', start: 0, end: 100 },
      { type: 'slider', start: 0, end: 100, show: false },
    ],
    series: [
      {
        name: '上涨占比',
        type: 'line',
        data: up,
        showSymbol: false,
        connectNulls: true,
        lineStyle: { width: 1.6, color: UP },
        itemStyle: { color: UP },
        markLine: {
          silent: true,
          symbol: 'none',
          label: { position: 'insideStartTop', formatter: '50%', fontSize: 10, color: '#8c8c8c' },
          lineStyle: { color: '#8c8c8c', type: 'dashed', width: 1 },
          data: [{ yAxis: 50 }],
        },
      },
      {
        name: '下跌占比',
        type: 'line',
        data: down,
        showSymbol: false,
        connectNulls: true,
        lineStyle: { width: 1.6, color: DOWN },
        itemStyle: { color: DOWN },
      },
    ],
  };
}

function mix(a: string, b: string, t: number): string {
  const parse = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  const [ar, ag, ab] = parse(a);
  const [br, bg, bb] = parse(b);
  const k = Math.max(0, Math.min(1, t));
  const hex = (value: number) => Math.round(value).toString(16).padStart(2, '0');
  return `#${hex(ar + (br - ar) * k)}${hex(ag + (bg - ag) * k)}${hex(ab + (bb - ab) * k)}`;
}

export function waterColor(row: MacroBreadthEtf, dark = false): string {
  const strength = Math.min(1, Math.abs(row.deviation) / 0.12);
  if (dark) {
    return row.above ? mix('#2a1215', '#f5222d', strength) : mix('#162312', '#52c41a', strength);
  }
  return row.above ? mix('#ffd6d6', UP, strength) : mix('#d9f7be', DOWN, strength);
}

export type MacroRegime = 'danger' | 'sentiment' | 'recovery' | 'normal';

export const MACRO_REGIME_ORDER: MacroRegime[] = ['danger', 'sentiment', 'recovery', 'normal'];

export const MACRO_REGIMES: Record<
  MacroRegime,
  { label: string; color: string; bg: string; description: string }
> = {
  danger: {
    label: '危险',
    color: '#cf1322',
    bg: 'rgba(207,19,34,0.12)',
    description: '沪深300 低于 MA250，且 breadth60 < 30%',
  },
  sentiment: {
    label: '短期情绪扰动',
    color: '#1677ff',
    bg: 'rgba(22,119,255,0.10)',
    description: '沪深300 高于 MA250，但 breadth60 < 30%',
  },
  recovery: {
    label: '尝试复苏',
    color: '#d46b08',
    bg: 'rgba(250,140,22,0.12)',
    description: '沪深300 低于 MA250，但 breadth60 ≥ 30%',
  },
  normal: {
    label: '市场正常博弈',
    color: '#389e0d',
    bg: 'rgba(82,196,26,0.10)',
    description: '沪深300 高于 MA250，且 breadth60 ≥ 30%',
  },
};

export function macroRegime(row: MacroHistoryPoint | null | undefined): MacroRegime | null {
  if (!row || row.close == null || row.ma250 == null || row.breadth60 == null) return null;
  const above = row.close >= row.ma250;
  const breadthOk = row.breadth60 >= row.threshold;
  if (above) return breadthOk ? 'normal' : 'sentiment';
  return breadthOk ? 'recovery' : 'danger';
}

/**
 * 四象限组合图：左轴是沪深300/MA250 偏离（0 为中轴），右轴是 breadth60
 * 实际值（30% 与左轴 0 对齐）；背景四色由两者相对各自中轴的位置决定。
 */
export function buildRegimeOption(history: MacroHistoryPoint[], compact = false): EChartsOption {
  const dates = history.map((row) => row.date);
  const maGap = history.map((row) =>
    row.close != null && row.ma250 ? Number(((row.close / row.ma250 - 1) * 100).toFixed(2)) : null,
  );
  const breadthGap = history.map((row) =>
    row.breadth60 != null ? Number(((row.breadth60 - row.threshold) * 100).toFixed(2)) : null,
  );
  const breadthValues = history.map((row) =>
    row.breadth60 != null ? Number((row.breadth60 * 100).toFixed(2)) : null,
  );
  const thresholdPct = (history.find((row) => row.threshold != null)?.threshold ?? 0.3) * 100;
  const values = [...maGap, ...breadthGap].filter((value): value is number => value != null);
  const biggest = values.length ? Math.max(...values.map((value) => Math.abs(value))) : 10;
  const maxAbs = Math.max(10, Math.ceil(biggest / 10) * 10);

  const regimes = history.map((row) => macroRegime(row));
  const series: Record<string, unknown>[] = [];

  series.push({
    name: '沪深300 / MA250 偏离',
    type: 'line',
    yAxisIndex: 0,
    data: maGap,
    showSymbol: false,
    connectNulls: true,
    lineStyle: { width: 1.8, color: '#ad6800' },
    itemStyle: { color: '#ad6800' },
  });
  series.push({
    name: 'breadth60',
    type: 'line',
    yAxisIndex: 1,
    data: breadthValues,
    showSymbol: false,
    connectNulls: true,
    lineStyle: { width: 1.8, color: BREADTH },
    itemStyle: { color: BREADTH },
    markLine: {
      silent: true,
      symbol: 'none',
      label: {
        position: 'end',
        formatter: `${thresholdPct.toFixed(0)}%`,
        color: BREADTH,
        fontSize: 10,
      },
      lineStyle: { color: BREADTH, type: 'dashed', width: 1 },
      data: [{ yAxis: thresholdPct }],
    },
  });
  // 背景系列放在最后，保证 seriesIndex 0 是可用于联动准星的数据线。
  for (const key of MACRO_REGIME_ORDER) {
    const ranges = rangesFromFlags(dates, regimes.map((regime) => regime === key), MACRO_REGIMES[key].bg);
    if (ranges.length === 0) continue;
    series.push({
      name: `regime-${key}`,
      type: 'line',
      data: [],
      silent: true,
      z: 0,
      symbol: 'none',
      lineStyle: { width: 0 },
      markArea: { silent: true, data: ranges },
    });
  }

  return {
    animation: false,
    legend: {
      data: ['沪深300 / MA250 偏离', 'breadth60'],
      top: 0,
      left: 'center',
      itemWidth: 14,
      textStyle: { fontSize: 11 },
    },
    tooltip: {
      trigger: 'axis',
      // 双 y 轴下 cross 会在左右轴各画一条水平线，纵坐标容易误读；只保留垂直准星。
      axisPointer: { type: 'line' },
      confine: true,
      formatter: (params: unknown) => {
        const rows = params as Array<{ dataIndex: number }>;
        const index = rows[0]?.dataIndex ?? 0;
        const row = history[index];
        if (!row) return '';
        const gap = row.close != null && row.ma250 ? row.close / row.ma250 - 1 : null;
        const bgap = row.breadth60 != null ? row.breadth60 - row.threshold : null;
        const regime = macroRegime(row);
        const meta = regime ? MACRO_REGIMES[regime] : null;
        return [
          `<div style="font-weight:600;margin-bottom:4px">${row.date}</div>`,
          `沪深300 ${num(row.close)} / MA250 ${num(row.ma250)} · 偏离 <b>${signedPct(gap)}</b>`,
          `breadth60 ${pct(row.breadth60)} / 阈值 ${pct(row.threshold)} · 距阈值 <b>${signedPct(bgap)}</b>`,
          meta
            ? `<span style="color:${meta.color};font-weight:600">${meta.label}</span> · ${meta.description}`
            : '四象限 —',
        ].join('<br/>');
      },
    },
    grid: { left: 58, right: 58, top: 34, bottom: 48 },
    xAxis: {
      type: 'category',
      data: dates,
      axisLabel: { fontSize: 10, formatter: (value: string) => value.slice(0, 7), hideOverlap: true },
      axisLine: { lineStyle: { color: '#d9d9d9' } },
    },
    yAxis: [
      {
        type: 'value',
        min: -maxAbs,
        max: maxAbs,
        name: compact ? '' : 'MA250 偏离',
        nameTextStyle: { color: '#ad6800', fontSize: 11 },
        axisLabel: { fontSize: 10, formatter: '{value}%', color: '#ad6800' },
        splitLine: { lineStyle: { color: '#f0f0f0' } },
      },
      {
        type: 'value',
        // breadth60 恒定在 0–100，取半幅 70 使 30% 位于图中央，同时保留 0/100 刻度。
        min: thresholdPct - 70,
        max: thresholdPct + 70,
        interval: 20,
        name: compact ? '' : 'breadth60',
        nameTextStyle: { color: BREADTH, fontSize: 11 },
        position: 'right',
        axisLabel: {
          fontSize: 10,
          color: BREADTH,
          formatter: (value: number) => (value < 0 || value > 100 ? '' : `${value}%`),
        },
        axisLine: { show: false },
        axisTick: { show: false },
        splitLine: { show: false },
      },
    ],
    dataZoom: [
      { type: 'inside', start: 0, end: 100 },
      { type: 'slider', start: 0, end: 100, height: 18, bottom: 6 },
    ],
    series,
  } as EChartsOption;
}

/** 今日盘中 breadth60：左轴自动缩放看波动，右轴同时展示上涨占比。 */
export function buildIntradayBreadthOption(
  points: MacroIntradayPoint[],
  threshold = 0.3,
  compact = false,
): EChartsOption {
  const times = points.map((point) => point.time);
  const values = points.map((point) => (point.breadth60 == null ? null : Number((point.breadth60 * 100).toFixed(2))));
  const upRatios = points.map((point) => {
    const total = point.up + point.down + point.flat;
    return total > 0 ? Number(((point.up / total) * 100).toFixed(2)) : null;
  });
  const thresholdPct = Number((threshold * 100).toFixed(0));
  const finite = values.filter((value): value is number => value != null);
  const lo = finite.length ? Math.min(...finite) : 0;
  const hi = finite.length ? Math.max(...finite) : 100;
  const span = Math.max(hi - lo, 0.6);
  const pad = Math.max(span * 0.3, 0.2);
  const yMin = Math.max(0, Number((lo - pad).toFixed(2)));
  const yMax = Math.min(100, Number((hi + pad).toFixed(2)));
  const thresholdVisible = thresholdPct >= yMin && thresholdPct <= yMax;
  return {
    animation: false,
    grid: compact
      ? { left: 42, right: 42, top: 38, bottom: 26 }
      : { left: 48, right: 52, top: 30, bottom: 28 },
    legend: {
      data: ["breadth60", "上涨占比"],
      top: 0,
      ...(compact ? { left: 4, itemGap: 8 } : { right: 8 }),
      itemWidth: compact ? 12 : 14,
      itemHeight: 8,
      textStyle: { fontSize: 10, color: "#8c8c8c" },
    },
    tooltip: {
      trigger: "axis",
      confine: true,
      formatter: (params: unknown) => {
        const rows = params as Array<{ dataIndex: number }>;
        const row = points[rows[0]?.dataIndex ?? 0];
        if (!row) return "";
        const total = row.up + row.down + row.flat;
        const upRatio = total > 0 ? row.up / total : null;
        return `${row.time} · 水上 ${row.above} / 水下 ${row.below}<br/>breadth60 <b>${pct(
          row.breadth60,
        )}</b> · 涨 ${row.up} / 跌 ${row.down} / 平 ${row.flat}<br/>上涨占比 ${pct(
          upRatio,
        )} · 中位涨跌 ${signedPct(row.median_pct)}<br/>沪深300 ${num(row.hs300_price)} (${signedPct(row.hs300_pct)})`;
      },
    },
    xAxis: {
      type: "category",
      data: times,
      axisLabel: { fontSize: compact ? 9 : 10, hideOverlap: true },
      axisLine: { lineStyle: { color: "#d9d9d9" } },
    },
    yAxis: [
      {
        type: "value",
        name: compact ? "" : "breadth60",
        nameTextStyle: { fontSize: 10, color: "#8c8c8c" },
        min: yMin,
        max: yMax,
        axisLabel: { fontSize: 10, formatter: "{value}%" },
        splitLine: { lineStyle: { color: "#f0f0f0" } },
      },
      {
        type: "value",
        name: compact ? "" : "上涨占比",
        nameTextStyle: { fontSize: 10, color: "#8c8c8c" },
        min: 0,
        max: 100,
        position: "right",
        axisLabel: { fontSize: 10, formatter: "{value}%" },
        splitLine: { show: false },
        axisLine: { show: false },
        axisTick: { show: false },
      },
    ],
    series: [
      {
        name: "breadth60",
        type: "line",
        yAxisIndex: 0,
        data: values,
        showSymbol: false,
        connectNulls: true,
        lineStyle: { width: 1.8, color: BREADTH },
        itemStyle: { color: BREADTH },
        areaStyle: { color: "rgba(19,194,194,0.12)" },
        markArea: {
          silent: true,
          itemStyle: { color: "rgba(207,19,34,0.055)" },
          // 当前视图完全在 30% 下方时，整个绘图区就是风险区；阈值进入视图后只填到阈值线。
          data: [[{ yAxis: yMin }, { yAxis: thresholdVisible ? thresholdPct : yMax }]],
        },
        markLine: {
          silent: true,
          symbol: "none",
          label: {
            position: "insideStartTop",
            formatter: thresholdVisible ? `阈值 ${thresholdPct}%` : `${thresholdPct}% 阈值（视图上方）`,
            fontSize: 10,
            color: thresholdVisible ? "#8c8c8c" : "#cf1322",
          },
          lineStyle: {
            color: "#bfbfbf",
            type: "dashed",
            width: 1,
          },
          // 视图放大时把阈值线落在顶边，作为“上方仍有 30% 阈值”的提示，而不是把纵轴拉回 0-100。
          data: [{ yAxis: thresholdVisible ? thresholdPct : yMax }],
        },
      },
      {
        name: "上涨占比",
        type: "line",
        yAxisIndex: 1,
        data: upRatios,
        showSymbol: false,
        connectNulls: true,
        lineStyle: { width: 1.2, color: UP, type: "dashed" },
        itemStyle: { color: UP },
      },
    ],
  };
}

