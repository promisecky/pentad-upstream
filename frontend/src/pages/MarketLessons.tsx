import { Alert, Card, Col, Divider, Row, Segmented, Space, Statistic, Tag, Typography } from 'antd';
import type { EChartsOption, LineSeriesOption } from 'echarts';
import { useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import ThemedECharts from '../components/common/ThemedECharts';
import { MACRO_REGIMES, type MacroRegime } from '../components/macro/macroOptions';

type LessonWin = {
  categories: string[];
  ohlc: number[][];
  states: (MacroRegime | null)[];
  ma60: (number | null)[];
  ma250: (number | null)[];
  breadth60: (number | null)[];
  breadth_n: (number | null)[];
};

type Kline = {
  categories: string[];
  ohlc: number[][];
  states: (MacroRegime | null)[];
  ma250: (number | null)[];
  breadth60: (number | null)[];
};

type HoldingPair = [string, number, number | null];

type HoldingsDaily = {
  dates: string[];
  core: (HoldingPair[] | null)[];
  core_day: (number | null)[];
  defense: (HoldingPair[] | null)[];
  defense_day: (number | null)[];
  gate: (boolean | null)[];
};

type RegimePoint = { date: string; close: number; ma250: number | null; breadth: number | null };

type WindowRegime = {
  start_state: MacroRegime | null;
  end_state: MacroRegime | null;
  trend_break: RegimePoint | null;
  breadth_break: RegimePoint | null;
  bear_start: RegimePoint | null;
  days: { total: number; normal: number; danger: number; sentiment: number; recovery: number };
};

type ChartCurves = {
  start: string;
  base_close: number;
  dates: string[];
  core: number[];
  defense: number[];
  gated?: number[];
  hs300: number[];
};

type DefenseWindow = {
  key: string;
  label: string;
  range: string;
  dates: string[];
  core: number[];
  gated: number[];
  defense: number[];
  hs300: number[];
  base_close: number;
  chart: ChartCurves;
  kline: Kline;
  chart_range: string;
  holdings_daily: HoldingsDaily;
  signal_date: string;
  switch_date: string;
  switch_cum: { core: number; gated: number; defense: number };
  end: { core: number; gated: number; defense: number; hs300: number };
  after: { core: number; gated: number; defense: number };
  regime: WindowRegime;
};

type TurnWindow = {
  dates: string[];
  core: number[];
  defense: number[];
  hs300: number[];
  base_close: number;
  chart: ChartCurves;
  kline: Kline;
  chart_range: string;
  holdings_daily: HoldingsDaily;
  decline: { from: string; to: string; core: number; defense: number; hs300: number; core_min: number };
  rally: { from: string; to: string; core: number; defense: number; hs300: number };
  end: { core: number; defense: number; hs300: number };
};

type LongBearStats = {
  range: string;
  days: number;
  episodes_raw: number;
  short_episodes: number;
  defense_share_raw: number;
  entries_locked: number;
  defense_share_locked: number;
  index_peak: { date: string; close: number };
  index_trough: { date: string; close: number };
  peak_trough: number;
  index_ret: number;
  nav: { dates: string[]; core: number[]; gated: number[]; defense: number[]; hs300: number[] };
  nav_end: { core: number; gated: number; defense: number; hs300: number };
  holdings_daily: HoldingsDaily;
};

type LessonsData = {
  names: Record<string, string>;
  defense_windows: DefenseWindow[];
  turn_window: TurnWindow;
  bear2021: LessonWin;
  long_bear: LongBearStats;
};

const UP = '#cf1322';
const DOWN = '#3f8600';
const MA60 = '#fa8c16';
const MA250 = '#1677ff';
const BREADTH = '#722ed1';

function Stat({ title, value, suffix }: { title: string; value: string; suffix?: string }) {
  return (
    <Col xs={12} md={6}>
      <Card size="small">
        <Statistic title={title} value={value} suffix={<Typography.Text type="secondary" style={{ fontSize: 12 }}>{suffix}</Typography.Text>} />
      </Card>
    </Col>
  );
}

function LessonNotes({ items }: { items: string[] }) {
  return (
    <Space direction="vertical" size={8} style={{ width: '100%' }}>
      {items.map((text, i) => (
        <Typography.Text key={i}>
          <Typography.Text strong>{i + 1}. </Typography.Text>
          {text}
        </Typography.Text>
      ))}
    </Space>
  );
}

function FigureHead({ no, proposition, scope }: { no: string; proposition: string; scope: string }) {
  return (
    <Space direction="vertical" size={2} style={{ display: 'flex', marginBottom: 10 }}>
      <Typography.Title level={5} style={{ margin: 0 }}>
        {no}｜{proposition}
      </Typography.Title>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        {scope}
      </Typography.Text>
    </Space>
  );
}

function BlockLabel({ children }: { children: ReactNode }) {
  return (
    <Typography.Text strong style={{ display: 'block', margin: '14px 0 6px' }}>
      {children}
    </Typography.Text>
  );
}

const fmtPct = (v: number | null) => (v === null ? '—' : `${v >= 0 ? '+' : ''}${v.toFixed(1)}%`);

// 牛熊定义直接复用宏观四象限（macroRegime 同一口径），不在本页另立一套。
function RegimeDefinition({ regime, range }: { regime: WindowRegime; range: string }) {
  const d = regime.days;
  const mix = d.sentiment + d.recovery;
  const start = regime.start_state ? MACRO_REGIMES[regime.start_state].label : '—';
  const end = regime.end_state ? MACRO_REGIMES[regime.end_state].label : '—';
  const bear = regime.bear_start;
  return (
    <Space direction="vertical" size={4} style={{ display: 'flex', marginBottom: 12 }}>
      <Typography.Text style={{ fontSize: 12 }}>
        <Typography.Text strong>我们的牛熊定义（收盘口径，与「宏观总览」四象限同源）：</Typography.Text>
        牛 = {MACRO_REGIMES.normal.description}；熊 = {MACRO_REGIMES.danger.description}（即防御触发条件）；其余为过渡（{MACRO_REGIMES.recovery.description} / {MACRO_REGIMES.sentiment.description}）。
      </Typography.Text>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        本段（{range}）起点为「{start}」，
        {bear
          ? ` ${bear.date} 起两条同时走坏 → 按定义进入熊市（breadth60 ${((bear.breadth ?? 0) * 100).toFixed(1)}%，沪深300 ${bear.close.toFixed(0)} < MA250 ${(bear.ma250 ?? 0).toFixed(0)}）；段末为「${end}」。`
          : ` 全程未出现两条同时走坏，段末为「${end}」。`}
        共 {d.total} 个交易日：牛 {d.normal} 天、过渡 {mix} 天、熊 {d.danger} 天。
      </Typography.Text>
    </Space>
  );
}

type EventMark = { date: string; label: string; color: string; at?: 'top' | 'bottom' };

function breadthSeries(win: LessonWin, showThresholdLabel = true): LineSeriesOption {
  return {
    name: 'breadth60',
    type: 'line' as const,
    data: win.breadth60,
    symbol: 'none',
    color: BREADTH,
    lineStyle: { width: 1.5, color: BREADTH },
    tooltip: { valueFormatter: (v: unknown) => (v === null ? '—' : `${Math.round(Number(v) * 100)}%`) },
    markLine: {
      symbol: 'none',
      silent: true,
      data: [
        {
          yAxis: 0.3,
          label: { show: showThresholdLabel, formatter: '30%', position: 'insideStartTop' as const, color: UP, fontSize: 10 },
          lineStyle: { color: UP, type: 'dashed' as const, width: 1 },
        },
      ],
    },
    markArea: {
      silent: true,
      data: [[{ yAxis: 0 }, { yAxis: 0.3 }]],
      itemStyle: { color: 'rgba(207, 19, 34, 0.07)' },
    },
  };
}

type RegimeBand = { start: string; end: string; state: MacroRegime };

// 背景色 = 宏观四象限逐日状态（与「宏观总览」同一口径，由后端预计算 states）。
function regimeBands(categories: string[], states: (MacroRegime | null)[]): RegimeBand[] {
  const bands: RegimeBand[] = [];
  let cur: MacroRegime | null = null;
  let start = '';
  states.forEach((s, i) => {
    if (s === cur) return;
    if (cur) bands.push({ start, end: categories[i - 1], state: cur });
    cur = s;
    start = categories[i];
  });
  if (cur) bands.push({ start, end: categories[categories.length - 1], state: cur });
  return bands;
}

function regimeMarkArea(categories: string[], states: (MacroRegime | null)[]) {
  const data = regimeBands(categories, states).map(
    (b) =>
      [
        { xAxis: b.start, itemStyle: { color: MACRO_REGIMES[b.state].bg } },
        { xAxis: b.end },
      ] as [{ xAxis: string; itemStyle: { color: string } }, { xAxis: string }],
  );
  return { silent: true, data };
}

const fmtSigned = (v: number | null) => (v === null ? '—' : `${v >= 0 ? '+' : ''}${(v * 100).toFixed(2)}%`);
const chgColor = (v: number | null) => (v === null ? '#8c8c8c' : v >= 0 ? UP : DOWN);

const tipRow = (html: string) => `<div style="margin:2px 0">${html}</div>`;
const stateChip = (s: MacroRegime | null) => {
  const m = s ? MACRO_REGIMES[s] : null;
  return m
    ? `<span style="color:${m.color};border:1px solid ${m.color};border-radius:3px;padding:0 4px;font-size:11px">${m.label}</span>`
    : '<span style="color:#8c8c8c">—</span>';
};

function holdingsText(pairs: HoldingPair[] | null | undefined, names: Record<string, string>) {
  if (!pairs || !pairs.length) return '<span style="color:#8c8c8c">—</span>';
  return pairs
    .map(([code, w, chg]) => `${names[code] ?? code} ${(w * 100).toFixed(0)}% <b style="color:${chgColor(chg)}">${fmtSigned(chg)}</b>`)
    .join(' · ');
}

type TipCtx = { hd: HoldingsDaily; names: Record<string, string>; cashLabel: string };

function macroTip(kline: Pick<Kline, 'categories' | 'states' | 'ma250' | 'breadth60'>, idx: number, close: number | null, base: number) {
  const ma = kline.ma250[idx];
  const b = kline.breadth60[idx];
  const def = close !== null && ma !== null && b !== null && close < ma && b < 0.3;
  return [
    tipRow(`${stateChip(kline.states[idx])} · 沪深300 ${close === null ? '—' : close.toFixed(0)}（${close === null ? '—' : fmtPct((close / base - 1) * 100)}）`),
    tipRow(
      `<span style="color:#8c8c8c">年线 ${ma === null ? '—' : ma.toFixed(0)} · 广度60 ${b === null ? '—' : `${(b * 100).toFixed(0)}%`} · 防御条件 </span>` +
        (def ? `<b style="color:${UP}">满足</b>` : '不满足'),
    ),
  ];
}

function holdingsRows(ctx: TipCtx, idx: number, extra?: { core: string; defense: string; cash: string }) {
  if (idx < 0 || idx >= ctx.hd.dates.length) return ['<div style="color:#8c8c8c">持仓：无节点数据</div>'];
  if (!ctx.hd.core[idx] && ctx.hd.gate[idx] === null) {
    return ['<div style="color:#8c8c8c">该日不在节点账本内（账本只覆盖窗口首末节点之间），折线按上一节点顺延</div>'];
  }
  const core = ctx.hd.core[idx];
  const defense = ctx.hd.defense[idx];
  const gate = ctx.hd.gate[idx];
  return [
    tipRow(`<b style="color:#fa541c">●</b> 原始策略（核心）${extra ? ` ${extra.core}` : ''} · 当日 ${fmtSigned(ctx.hd.core_day[idx])}`),
    tipRow(`<span style="color:#8c8c8c">持仓 </span>${holdingsText(core, ctx.names)}`),
    tipRow(`<b style="color:#13c2c2">●</b> 策略+防御${extra ? ` ${extra.defense}` : ''} · 当日 ${defense ? fmtSigned(ctx.hd.defense_day[idx]) : '—'}`),
    tipRow(`<span style="color:#8c8c8c">持仓 </span>${defense ? holdingsText(defense, ctx.names) : '<span style="color:#8c8c8c">同核心（未触发防御）</span>'}`),
    tipRow(`<b style="color:#8c8c8c">●</b> ${ctx.cashLabel}${extra ? ` ${extra.cash}` : ''} · ${gate === false ? '现金 0%' : gate === true ? '同核心' : '—'}`),
  ];
}

function tooltipIndex(params: unknown) {
  const arr = (Array.isArray(params) ? params : [params]) as Array<{ dataIndex?: number }>;
  return arr[0]?.dataIndex ?? 0;
}

function candleOption(
  win: LessonWin,
  events: EventMark[],
  opts: { zoom?: boolean; breadth?: boolean; nav?: LongBearStats['nav']; ctx: TipCtx },
): EChartsOption {
  const showBreadth = opts.breadth ?? false;
  const nav = opts.nav;
  const navBase = nav ? win.ohlc[Math.max(0, win.categories.indexOf(nav.dates[0]))][1] : 0;
  const navIndex = nav ? new Map(nav.dates.map((d, i) => [d, i])) : null;
  const navLines = nav
    ? [
        { name: '原始策略（核心）', color: '#fa541c', data: nav.core, dashed: false, width: 2 },
        { name: '策略+防御', color: '#13c2c2', data: nav.defense, dashed: false, width: 2 },
        { name: '年线空仓（现金）', color: '#8c8c8c', data: nav.gated, dashed: true, width: 1.5 },
      ]
    : [];
  const navPrice: number[] = [];
  navLines.forEach((l) => l.data.forEach((v) => navPrice.push(v * navBase)));
  const navLastDate = nav ? nav.dates[nav.dates.length - 1] : '';
  const navLastIdx = nav ? win.categories.indexOf(navLastDate) : -1;
  const lows = win.ohlc.map((o) => o[2]);
  const highs = win.ohlc.map((o) => o[3]);
  const yMin = nav ? Math.floor(Math.min(...lows, ...navPrice) / 500) * 500 : 0;
  const yMax = nav ? Math.ceil(Math.max(...highs, ...navPrice) / 500) * 500 : 0;
  const breadthAxis = {
    type: 'value' as const,
    min: 0,
    max: 1,
    splitNumber: 2,
    position: 'right' as const,
    axisLabel: { formatter: (v: number) => `${Math.round(v * 100)}%`, fontSize: 10 },
    splitLine: { show: false },
  };
  const priceAxis = nav
    ? { type: 'value' as const, min: yMin, max: yMax }
    : { type: 'value' as const, scale: true };
  const navAxis = nav
    ? {
        type: 'value' as const,
        gridIndex: 0,
        position: 'right' as const,
        min: Math.round((yMin / navBase) * 1000) / 1000,
        max: Math.round((yMax / navBase) * 1000) / 1000,
        splitLine: { show: false },
        axisLabel: { formatter: (v: number) => `${v.toFixed(1)}×`, fontSize: 10 },
      }
    : null;
  const asPrice = (arr: number[]) =>
    win.categories.map((d) => {
      const i = navIndex?.get(d);
      return i === undefined ? null : Math.round(arr[i] * navBase * 100) / 100;
    });
  return {
    animation: false,
    legend: {
      top: 0,
      data: ['沪深300', ...navLines.map((l) => l.name), 'MA60', 'MA250', ...(showBreadth ? ['breadth60'] : [])],
    },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'cross' },
      confine: true,
      extraCssText: 'max-width:640px;max-height:78vh;overflow:auto;white-space:normal;',
      formatter: (params: unknown) => {
        const idx = tooltipIndex(params);
        const day = win.categories[idx];
        const close = win.ohlc[idx]?.[1] ?? null;
        const nidx = navIndex?.get(day);
        const mult = (arr: number[] | undefined) => (nidx === undefined || !arr ? '—' : `${arr[nidx].toFixed(2)}×`);
        const rows = [
          `<div style="font-weight:600;margin-bottom:4px">${day}</div>`,
          ...macroTip(win, idx, close, navBase),
          ...holdingsRows(opts.ctx, idx, nav && nidx !== undefined
            ? { core: mult(nav.core), defense: mult(nav.defense), cash: mult(nav.gated) }
            : undefined),
        ];
        return `<div style="padding:8px 10px;font-size:12px;line-height:1.6;min-width:280px">${rows.join('')}</div>`;
      },
    },
    axisPointer: showBreadth ? { link: [{ xAxisIndex: 'all' }] } : undefined,
    grid: showBreadth
      ? [
          { left: 52, right: 56, top: 56, height: nav ? 280 : 240 },
          { left: 52, right: 56, top: nav ? 392 : 344, height: 72 },
        ]
      : { left: 52, right: 56, top: opts.zoom ? 64 : 56, bottom: opts.zoom ? 52 : 28 },
    xAxis: showBreadth
      ? [
          { type: 'category', data: win.categories, boundaryGap: true, axisLabel: { show: false }, axisTick: { show: false } },
          { type: 'category', gridIndex: 1, data: win.categories, boundaryGap: true },
        ]
      : { type: 'category', data: win.categories, boundaryGap: true },
    yAxis: showBreadth
      ? [priceAxis, { ...breadthAxis, gridIndex: 1 }, ...(navAxis ? [navAxis] : [])]
      : navAxis
        ? [priceAxis, navAxis]
        : priceAxis,
    dataZoom: opts.zoom
      ? [
          { type: 'inside', xAxisIndex: showBreadth ? [0, 1] : 0 },
          { type: 'slider', xAxisIndex: showBreadth ? [0, 1] : 0, height: 16, bottom: 6 },
        ]
      : undefined,
    series: [
      {
        name: '沪深300',
        type: 'candlestick',
        data: win.ohlc,
        itemStyle: { color: UP, color0: DOWN, borderColor: UP, borderColor0: DOWN },
        ...(nav && navLastIdx >= 0
          ? {
              markPoint: {
                silent: true,
                symbol: 'circle',
                symbolSize: 1,
                itemStyle: { color: 'transparent' },
                label: {
                  show: true,
                  formatter: `${nav.hs300[nav.hs300.length - 1].toFixed(2)}×`,
                  position: 'top',
                  color: '#8c8c8c',
                  fontSize: 11,
                },
                data: [{ name: '沪深300', coord: [navLastDate, win.ohlc[navLastIdx][1]] }],
              },
            }
          : {}),
        markArea: regimeMarkArea(win.categories, win.states),
        markLine: {
          symbol: 'none',
          silent: true,
          data: events.map((e) => ({
            name: e.label,
            xAxis: e.date,
            lineStyle: { color: e.color, type: 'dashed' },
            label: {
              formatter: e.label.replace(' ', '\n'),
              position: e.at === 'bottom' ? 'insideStartBottom' : 'insideEndTop',
              rotate: 0,
              color: e.color,
              fontSize: 11,
              lineHeight: 14,
            },
          })),
        },
      },
      ...navLines.map((l) => ({
        name: l.name,
        type: 'line' as const,
        data: asPrice(l.data),
        symbol: 'none' as const,
        connectNulls: true,
        color: l.color,
        lineStyle: { width: l.width, color: l.color, type: l.dashed ? ('dashed' as const) : ('solid' as const) },
        tooltip: {
          valueFormatter: (v: unknown) => (v === null ? '—' : `${(Number(v) / navBase).toFixed(2)}×`),
        },
        endLabel: {
          show: true,
          formatter: () => `${l.data[l.data.length - 1].toFixed(2)}×`,
          color: l.color,
          fontSize: 11,
        },
      })),
      { name: 'MA60', type: 'line' as const, data: win.ma60, symbol: 'none', color: MA60, lineStyle: { width: 1, color: MA60, type: 'dashed' as const } },
      { name: 'MA250', type: 'line', data: win.ma250, symbol: 'none', color: MA250, lineStyle: { width: 1.5, color: MA250 } },
      ...(showBreadth ? [{ ...breadthSeries(win), xAxisIndex: 1, yAxisIndex: 1 }] : []),
    ],
  };
}

type KlineLine = {
  name: string;
  color: string;
  dates: string[];
  data: number[];
  end: number;
  dashed?: boolean;
  width?: number;
  flat?: boolean;
};

// K 线做底，策略累计涨跌折算成指数点位叠上去；右轴保留涨跌幅口径。
function strategyKlineOption(kline: Kline, baseClose: number, lines: KlineLine[], marks: EventMark[], ctx: TipCtx): EChartsOption {
  const maps = lines.map((l) => new Map(l.dates.map((d, i) => [d, i])));
  const asPrice = (l: KlineLine, map: Map<string, number>) =>
    kline.categories.map((d) => {
      if (l.flat) return baseClose;
      const i = map.get(d);
      return i === undefined ? null : Math.round(baseClose * (1 + l.data[i] / 100) * 100) / 100;
    });
  const lineVals: number[] = [];
  lines.forEach((l) => {
    if (!l.flat) l.data.forEach((v) => lineVals.push(baseClose * (1 + v / 100)));
  });
  const lows = kline.ohlc.map((o) => o[2]);
  const highs = kline.ohlc.map((o) => o[3]);
  const yMin = Math.floor(Math.min(...lows, ...lineVals) / 250) * 250;
  const yMax = Math.ceil(Math.max(...highs, ...lineVals) / 250) * 250;
  const pct = (v: number) => `${v > 0 ? '+' : ''}${v.toFixed(1)}%`;
  // 时间轴向两侧延长过，但策略只覆盖原窗口：末端标注锚在窗口末日，不是延长后的最后一根蜡烛。
  const segEndDate = lines[0]?.dates[lines[0].dates.length - 1];
  const segIdx = segEndDate ? kline.categories.indexOf(segEndDate) : -1;
  const labelDate = segIdx >= 0 ? segEndDate! : kline.categories[kline.categories.length - 1];
  const labelClose = segIdx >= 0 ? kline.ohlc[segIdx][1] : kline.ohlc[kline.ohlc.length - 1][1];
  return {
    animation: false,
    legend: { top: 0, data: ['沪深300', ...lines.map((l) => l.name)] },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'cross' },
      confine: true,
      extraCssText: 'max-width:640px;max-height:78vh;overflow:auto;white-space:normal;',
      formatter: (params: unknown) => {
        const idx = tooltipIndex(params);
        const day = kline.categories[idx];
        const close = kline.ohlc[idx]?.[1] ?? null;
        const cum = lines.map((l) => {
          if (l.flat) return 0;
          let best = -1;
          for (let k = 0; k < l.dates.length && l.dates[k] <= day; k += 1) best = k;
          return best < 0 ? null : l.data[best];
        });
        const rows = [
          `<div style="font-weight:600;margin-bottom:4px">${day}</div>`,
          ...macroTip(kline, idx, close, baseClose),
          ...holdingsRows(ctx, idx, {
            core: `累计 ${fmtPct(cum[0] ?? null)}`,
            defense: `累计 ${fmtPct(cum[1] ?? null)}`,
            cash: `累计 ${fmtPct(cum[2] ?? null)}`,
          }),
        ];
        return `<div style="padding:8px 10px;font-size:12px;line-height:1.6;min-width:280px">${rows.join('')}</div>`;
      },
    },
    grid: { left: 56, right: 72, top: 48, bottom: 58 },
    xAxis: { type: 'category', data: kline.categories, boundaryGap: true },
    yAxis: [
      { type: 'value', min: yMin, max: yMax },
      {
        type: 'value',
        position: 'right',
        min: Math.round((yMin / baseClose - 1) * 1000) / 10,
        max: Math.round((yMax / baseClose - 1) * 1000) / 10,
        splitLine: { show: false },
        axisLabel: { formatter: (v: number) => `${v.toFixed(0)}%`, fontSize: 10 },
      },
    ],
    dataZoom: [
      { type: 'inside', xAxisIndex: 0 },
      { type: 'slider', xAxisIndex: 0, height: 16, bottom: 8 },
    ],
    series: [
      {
        name: '沪深300',
        type: 'candlestick',
        data: kline.ohlc,
        itemStyle: { color: UP, color0: DOWN, borderColor: UP, borderColor0: DOWN },
        markArea: regimeMarkArea(kline.categories, kline.states),
        markPoint: {
          silent: true,
          symbol: 'circle',
          symbolSize: 1,
          itemStyle: { color: 'transparent' },
          label: {
            show: true,
            formatter: pct((labelClose / baseClose - 1) * 100),
            position: 'top',
            color: '#8c8c8c',
            fontSize: 11,
          },
          data: [{ name: '沪深300', coord: [labelDate, labelClose] }],
        },
        markLine: {
          symbol: 'none',
          silent: true,
          data: marks.map((e) => ({
            name: e.label,
            xAxis: e.date,
            lineStyle: { color: e.color, type: 'dashed' },
            label: { formatter: e.label, position: 'insideEndTop', rotate: 0, color: e.color, fontSize: 11 },
          })),
        },
      },
      ...lines.map((l, i) => ({
        name: l.name,
        type: 'line' as const,
        data: asPrice(l, maps[i]),
        symbol: 'none' as const,
        connectNulls: true,
        color: l.color,
        lineStyle: { width: l.width ?? 2, color: l.color, type: l.dashed ? ('dashed' as const) : ('solid' as const) },
        tooltip: { valueFormatter: (v: unknown) => (v === null ? '—' : pct((Number(v) / baseClose - 1) * 100)) },
        endLabel: { show: true, formatter: () => pct(l.end), color: l.color, fontSize: 11 },
      })),
    ],
  };
}

function defenseOption(dw: DefenseWindow, names: Record<string, string>): EChartsOption {
  const c = dw.chart;
  return strategyKlineOption(
    dw.kline,
    c.base_close,
    [
      { name: '原始策略（核心）', color: '#fa541c', dates: c.dates, data: c.core, end: c.core[c.core.length - 1] },
      { name: '策略+防御', color: '#13c2c2', dates: c.dates, data: c.defense, end: c.defense[c.defense.length - 1] },
      { name: '年线限制（现金）', color: '#8c8c8c', dates: c.dates, data: c.gated ?? [], end: c.gated ? c.gated[c.gated.length - 1] : 0, dashed: true, width: 1.5 },
    ],
    [{ date: dw.switch_date, label: `${dw.switch_date.slice(5)} 节点切防御`, color: MA250 }],
    { hd: dw.holdings_daily, names, cashLabel: '年线限制（现金）' },
  );
}

function turnKlineOption(tw: TurnWindow, names: Record<string, string>): EChartsOption {
  const c = tw.chart;
  return strategyKlineOption(
    tw.kline,
    c.base_close,
    [
      { name: '原始策略（核心）', color: '#fa541c', dates: c.dates, data: c.core, end: c.core[c.core.length - 1] },
      { name: '策略+防御', color: '#13c2c2', dates: c.dates, data: c.defense, end: c.defense[c.defense.length - 1] },
      { name: '空仓（现金）', color: '#8c8c8c', dates: tw.kline.categories, data: [], end: 0, dashed: true, width: 1.5, flat: true },
    ],
    [{ date: tw.decline.to, label: `${tw.decline.to.slice(5)} 反转起点`, color: UP }],
    { hd: tw.holdings_daily, names, cashLabel: '空仓（现金）' },
  );
}

function ReferenceChapter({ windows, turn, names }: { windows: DefenseWindow[]; turn: TurnWindow; names: Record<string, string> }) {
  const [key, setKey] = useState(windows[0].key);
  const w = windows.find((x) => x.key === key) ?? windows[0];
  const money = (pct: number) => (120 * (1 + pct / 100)).toFixed(1);
  const afterMoney = (pct: number) => (100 * (1 + pct / 100)).toFixed(0);
  const recover = (100 / (100 + w.after.core)) * 100 - 100;
  const late = w.switch_cum.core <= -25;
  const sub = (text: string) => <Typography.Text type="secondary" style={{ fontSize: 12 }}>{text}</Typography.Text>;
  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card size="small">
        <FigureHead
          no="图 1"
          proposition="120 万跌到 100 万：分水岭不是跌幅，是参照点"
          scope={`${w.label}（${w.range}）· ${w.regime.days.total} 个交易日 · 信号 ${w.signal_date} 触发，${w.switch_date} 节点执行 · 可切换 2026 / 2015 / 2018 三段真实下跌`}
        />
        <Space wrap style={{ marginBottom: 8 }}>
          <Typography.Text type="secondary">换一段真实的下跌：</Typography.Text>
          <Segmented
            options={windows.map((x) => ({ label: x.label, value: x.key }))}
            value={w.key}
            onChange={(v) => setKey(String(v))}
          />
        </Space>
        <RegimeDefinition regime={w.regime} range={w.range} />
        <ThemedECharts option={defenseOption(w, names)} style={{ height: 400 }} notMerge />
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          蜡烛 = 沪深300 日线；折线为三种做法相对 {w.chart.start} 收盘的净值，自图表左端起点起算（右轴 = 涨跌幅，末端标注到窗口末日 {w.dates[w.dates.length - 1]} 的累计）；信号 {w.signal_date} 触发，{w.switch_date} 节点开始按防御 / 现金记账。背景四色 = 宏观四象限（红 危险 / 蓝 短期情绪扰动 / 橙 尝试复苏 / 绿 正常）；时间轴已延长至 {w.chart_range}，可滚轮或拖动滑条缩放；悬停查看当日持仓与涨跌。
        </Typography.Text>
        <Divider style={{ margin: '14px 0 10px' }} />
        <BlockLabel>释义 · 决定下一步动作的，不是亏了多少，是你拿什么当起点</BlockLabel>
        <Typography.Paragraph style={{ marginBottom: 8 }}>
          同一个 100 万：拿 120 万记账，它是“亏 20 万”，人会本能加风险等回本；拿 100 万当新起点，问题只剩一句——如果今天是空仓，我还会买成现在这样吗？防御不承诺把 120 万赚回来，它只承诺让你还留在场上。图上三条线的差距，就是“容错”的价格。
        </Typography.Paragraph>
        {late && (
          <Typography.Paragraph type="warning" style={{ marginBottom: 8 }}>
            注意：这一段切换太晚，执行时核心已经 {fmtPct(w.switch_cum.core)}，三条线都没守住 120 万——能守住的只有“从切换那天重新记账”的起点。
          </Typography.Paragraph>
        )}
        <Row gutter={[12, 12]}>
          <Stat title="继续核心 · 120 万起" value={`${money(w.end.core)} 万`} suffix={fmtPct(w.end.core)} />
          <Stat title="切防御 · 120 万起" value={`${money(w.end.defense)} 万`} suffix={fmtPct(w.end.defense)} />
          <Stat title="年线空仓 · 120 万起" value={`${money(w.end.gated)} 万`} suffix={fmtPct(w.end.gated)} />
          <Stat title="沪深300 · 120 万起" value={`${money(w.end.hs300)} 万`} suffix={fmtPct(w.end.hs300)} />
        </Row>
        <BlockLabel>把切防御那一刻当成 100 万新起点</BlockLabel>
        <Row gutter={[12, 12]}>
          <Col xs={12} md={6}>
            <Statistic title={`核心 · ${w.switch_date} 之后`} value={`${afterMoney(w.after.core)} 万`} suffix={sub(fmtPct(w.after.core))} />
          </Col>
          <Col xs={12} md={6}>
            <Statistic title="防御 · 切防御之后" value={`${afterMoney(w.after.defense)} 万`} suffix={sub(fmtPct(w.after.defense))} />
          </Col>
          <Col xs={12} md={6}>
            <Statistic title="现金 · 年线空仓之后" value={`${afterMoney(w.after.gated)} 万`} suffix={sub(fmtPct(w.after.gated))} />
          </Col>
          <Col xs={12} md={6}>
            <Statistic title="核心回本需要" value={`+${recover.toFixed(1)}%`} suffix={sub(`从 ${afterMoney(w.after.core)} 万回到 100 万`)} />
          </Col>
        </Row>
        <BlockLabel>为什么 100 万在不在手上，取决于你拿什么记账</BlockLabel>
        <LessonNotes
          items={[
            '回本的算术站在新起点这边：−10% 要 +11%，−20% 要 +25%，−30% 要 +43%，−50% 要 +100%。亏损越深，回本越贵；而“回本”本身就是把参照点锁在高点的说法。',
            `数字不靠感觉：切防御后核心再走 ${fmtPct(w.after.core)}，防御 ${fmtPct(w.after.defense)}，现金 ${fmtPct(w.after.gated)}。防御不会让你赚钱，它让你还留在 100 万这个新起点上。`,
            '空仓要求两次都对（卖出点、买回点）；2024-09 那 5 天指数 +25%，等“确认牛市”再进的人第一周不在场——下面的图 2 就是这段。换仓只要求方向大致对：40% 权益 + 60% 国债。',
            `切防御不会挑时点：${w.switch_date} 执行时核心已经 ${fmtPct(w.switch_cum.core)}，这部分是“慢”的成本。不想付，就需要单镜头更快、但误报更多（2016 年就会在攻防之间反复切换）。`,
          ]}
        />
      </Card>

      <Card size="small">
        <FigureHead
          no="图 2"
          proposition="空仓躲过了下跌，也躲过了反转第一波"
          scope={`2024 全年走势 · 下跌段 ${turn.decline.from} → ${turn.decline.to} · 反转段 ${turn.rally.from} → ${turn.rally.to}`}
        />
        <ThemedECharts option={turnKlineOption(turn, names)} style={{ height: 360 }} notMerge />
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          蜡烛 = 沪深300 日线（时间轴为 2024 全年，{turn.chart_range}）；折线为 v1 周度节点净值，相对 {turn.chart.start} 收盘自左端起算（右轴 = 相对左端起点的涨跌，末端即 2024-10-08 累计），下方分段统计仍按 2024-08-02 记账；空仓按 0% 计（现金无收益，忽略货基）。背景四色 = 宏观四象限；悬停查看当日持仓与涨跌。
        </Typography.Text>
        <Divider style={{ margin: '14px 0 10px' }} />
        <BlockLabel>释义 · 空仓要求两次都对，换仓只要求方向大致对</BlockLabel>
        <Typography.Paragraph style={{ marginBottom: 8 }}>
          全程空仓就是一条 0% 的直线：下跌段（{turn.decline.from} → {turn.decline.to}）核心最深 {fmtPct(turn.decline.core_min)}，空仓确实躲过了；但反转段（{turn.rally.from} → {turn.rally.to}）沪深300 {fmtPct(turn.rally.hs300)}、核心 {fmtPct(turn.rally.core)}、防御 {fmtPct(turn.rally.defense)}，空仓一分没赚。等年线重新确认再进场，第一波已经走完；防御保留 40% 权益，所以它一直在场。
        </Typography.Paragraph>
        <BlockLabel>下跌段：{turn.decline.from} → {turn.decline.to}</BlockLabel>
        <Row gutter={[12, 12]}>
          <Col xs={12} md={6}>
            <Statistic title="空仓" value="0.0%" suffix={sub(`沪深300 ${fmtPct(turn.decline.hs300)}`)} />
          </Col>
          <Col xs={12} md={6}>
            <Statistic title="原始策略（核心）" value={fmtPct(turn.decline.core)} suffix={sub(`段内最深 ${fmtPct(turn.decline.core_min)}`)} />
          </Col>
          <Col xs={12} md={6}>
            <Statistic title="策略+防御" value={fmtPct(turn.decline.defense)} suffix={sub('40% 权益缓冲')} />
          </Col>
          <Col xs={12} md={6}>
            <Statistic title="沪深300" value={fmtPct(turn.decline.hs300)} />
          </Col>
        </Row>
        <BlockLabel>反转段：{turn.rally.from} → {turn.rally.to}</BlockLabel>
        <Row gutter={[12, 12]}>
          <Col xs={12} md={6}>
            <Statistic title="空仓" value="0.0%" suffix={sub('一分没赚')} />
          </Col>
          <Col xs={12} md={6}>
            <Statistic title="原始策略（核心）" value={fmtPct(turn.rally.core)} suffix={sub(`段末 ${fmtPct(turn.end.core)}`)} />
          </Col>
          <Col xs={12} md={6}>
            <Statistic title="策略+防御" value={fmtPct(turn.rally.defense)} suffix={sub(`段末 ${fmtPct(turn.end.defense)}`)} />
          </Col>
          <Col xs={12} md={6}>
            <Statistic title="沪深300" value={fmtPct(turn.rally.hs300)} />
          </Col>
        </Row>
      </Card>
    </Space>
  );
}

function LongBearChapter({ win, stats, names }: { win: LessonWin; stats: LongBearStats; names: Record<string, string> }) {
  const events: EventMark[] = [
    { date: stats.index_peak.date, label: '2021-02 顶', color: UP, at: 'top' },
    { date: stats.index_trough.date, label: '2024-09 底', color: DOWN, at: 'bottom' },
  ];
  const navX = (pct: number) => `${(1 + pct / 100).toFixed(2)}×`;
  return (
    <Card size="small">
      <FigureHead
        no="图 3"
        proposition="危险区反复开关，市场在逼你交易"
        scope={`${stats.range} · ${stats.days} 个交易日 · 逐日双条件触发 ${stats.episodes_raw} 次，节点锁定后实际防御 ${stats.entries_locked} 次`}
      />
      <ThemedECharts
        option={candleOption(win, events, { zoom: true, breadth: true, nav: stats.nav, ctx: { hd: stats.holdings_daily, names, cashLabel: '年线空仓（现金）' } })}
        style={{ height: 520 }}
        notMerge
      />
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        背景四色 = 宏观四象限逐日状态（红 危险 / 蓝 短期情绪扰动 / 橙 尝试复苏 / 绿 正常），不做节点锁定——这正是“一会脱离危险区、一会又回来”的样子；悬停查看当日持仓、单只涨跌与组合当日；折线为 {stats.nav.dates[0]} 把 1 份钱按各策略记账、折算成指数点位（右轴即净值倍数，起点 1.0×）：原始策略 {navX(stats.nav_end.core)}、策略+防御 {navX(stats.nav_end.defense)}、年线空仓 {navX(stats.nav_end.gated)}；蜡烛本身即沪深300（{navX(stats.nav_end.hs300)}）。
      </Typography.Text>
      <Divider style={{ margin: '14px 0 10px' }} />
      <BlockLabel>释义 · 规则不消除噪声，只把噪声压缩成少数几次决策</BlockLabel>
      <Typography.Paragraph style={{ marginBottom: 8 }}>
        {stats.range}（{stats.days} 个交易日），沪深300 从 {stats.index_peak.date} 收盘 {stats.index_peak.close.toFixed(0)} 跌到 {stats.index_trough.date} 的 {stats.index_trough.close.toFixed(0)}（{fmtPct(stats.peak_trough)}），到区间末仍 {fmtPct(stats.index_ret)}。过程不是一条直线：逐日“广度&lt;30% 且指数&lt;年线”共触发 {stats.episodes_raw} 次，其中 {stats.short_episodes} 次只持续 1–2 个交易日；节点锁定后实际防御只有 {stats.entries_locked} 次。没有规则时，这 {stats.episodes_raw} 次反复就是 {stats.episodes_raw} 次情绪决策；规则把它压成 {stats.entries_locked} 次，代价是反转时慢半拍。
      </Typography.Paragraph>
      <Row gutter={[12, 12]}>
        <Stat title="逐日双条件触发" value={`${stats.episodes_raw} 次`} suffix={`${stats.short_episodes} 次只持续 1–2 天`} />
        <Stat title="节点锁定后实际防御" value={`${stats.entries_locked} 次`} suffix={`防御天数占比 ${stats.defense_share_locked}%`} />
        <Stat title="指数峰 → 谷" value={fmtPct(stats.peak_trough)} suffix={`${stats.index_peak.date} → ${stats.index_trough.date}`} />
        <Stat title="防御策略 · 1 起点" value={fmtPct(stats.nav_end.defense)} suffix={`核心 ${fmtPct(stats.nav_end.core)} · 指数 ${fmtPct(stats.nav_end.hs300)}`} />
      </Row>
      <BlockLabel>为什么反复会逼人交易</BlockLabel>
      <LessonNotes
        items={[
          `反复是常态：2021 年 9–11 月就 4 次触发，每次只待 1 个交易日；2022-01 那次却持续到 05-30。事前分不清“假摔”还是“真破位”，没有规则就只能被行情牵着走。`,
          `谁的体验最差：公募有申赎确认与仓位约束，来不及在这种节奏里进出；私募能快，但一旦押错风格（比如反弹里选错板块），亏损会比指数更深。市场就是用这种反复逼你交易。`,
          `规则的作用：节点锁定把 ${stats.episodes_raw} 次逐日触发压缩成 ${stats.entries_locked} 次实际切换，防御还是 40% 权益 + 60% 国债而不是清仓；代价是反转第一波慢半拍（见上一节的图 2）。`,
          `单押一个策略的体验：纯指数在 2024-09 一周 +25% 很爽，但前面要先扛住 ${fmtPct(stats.peak_trough)}；同一起点跑完三年半，防御 ${fmtPct(stats.nav_end.defense)}、核心 ${fmtPct(stats.nav_end.core)}、年线空仓 ${fmtPct(stats.nav_end.gated)}、指数 ${fmtPct(stats.nav_end.hs300)}，代价是 ${stats.entries_locked} 次决策。没有一种拿法能同时给你“不回撤”和“不错过”。`,
        ]}
      />
    </Card>
  );
}

export default function MarketLessons() {
  const [data, setData] = useState<LessonsData | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetch(`${import.meta.env.BASE_URL}lessons/hs300.json`)
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json() as Promise<LessonsData>;
      })
      .then((json) => {
        if (!cancelled) setData(json);
      })
      .catch((e: Error) => {
        if (!cancelled) setError(e.message);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card size="small">
        <Space direction="vertical" size={8} style={{ width: '100%' }}>
          <Space align="baseline" wrap>
            <Typography.Title level={4} style={{ margin: 0 }}>
              市场课：下跌、空仓与反复拉扯
            </Typography.Title>
            <Tag color="blue">真实节点数据</Tag>
          </Space>
          <Typography.Text type="secondary">
            不预测涨跌，只管理状态。三张图各讲一个道理，每张都按「标题 → 走势图 → 释义」阅读：图 1 用 2026 / 2015 / 2018 三段真实下跌说明“120 万跌到 100 万，决定动作的是参照点”；图 2 用 2024-09 反转说明“空仓躲过了下跌，也躲过了反转第一波”；图 3 用 2021–24 长熊说明“危险区反复开关，市场在逼你交易”。数据取自本地种子数据（截至 2026-12-04）。
          </Typography.Text>
        </Space>
      </Card>

      {error && <Alert type="error" showIcon message="课程数据加载失败" description={error} />}
      {!data && !error && <Card loading />}
      {data && (
        <>
          <ReferenceChapter windows={data.defense_windows} turn={data.turn_window} names={data.names} />
          <LongBearChapter win={data.bear2021} stats={data.long_bear} names={data.names} />
        </>
      )}

      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        旧口径 v1 周度节点，仅用于说明形态，不构成投资建议。
      </Typography.Text>
    </Space>
  );
}
