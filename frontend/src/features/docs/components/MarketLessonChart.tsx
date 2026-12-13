import { useMemo } from 'react';
import { Card, Col, Grid, Row, Space, Statistic, Typography } from 'antd';
import type { EChartsOption } from 'echarts';
import ThemedECharts from '@/shared/charts/ThemedECharts';
import { MACRO_REGIMES, type MacroRegime } from '@/features/macro/regime';
import lessonData from '../data/marketLessons.json';

const { Text } = Typography;

type SeriesDef = {
  key: string;
  name: string;
  color: string;
  dashed: boolean;
  values: (number | null)[];
};

type StatDef = { label: string; value: string; suffix?: string };

type MarkDef = {
  date: string;
  label: string;
  color: string;
  position?: 'top' | 'bottom';
};

type LongestEpisode = { start: string; end: string; days: number; label: string };

type HoldingDef = [string, number, number | null, number | null];

type RegimeSwitch = { date: string; type: 'bear' | 'bull' };

type WindowData = {
  key: string;
  title: string;
  start: string;
  end: string;
  dates: string[];
  ohlc: number[][];
  close: number[];
  ma250: (number | null)[];
  breadth60: (number | null)[];
  threshold: number;
  states: (string | null)[];
  series: SeriesDef[];
  names: Record<string, string | null>;
  holdings: HoldingDef[][];
  cash_weight: (number | null)[];
  portfolio_state: (string | null)[];
  is_rebalance: boolean[];
  reason_text: (string | null)[];
  risk_condition: boolean[];
  regime_switches: RegimeSwitch[];
  marks: MarkDef[];
  longest_episode: LongestEpisode | null;
  stats: StatDef[];
  caption: string;
  note: string;
};

const DATA = lessonData as unknown as { windows: Record<string, WindowData> };

const KEY_LONG = '2021-2024';

function asRegime(value: string | null): MacroRegime | null {
  if (!value || !(value in MACRO_REGIMES)) return null;
  return value as MacroRegime;
}

function regimeAreaData(dates: string[], states: (string | null)[]) {
  const data: [Record<string, unknown>, Record<string, unknown>][] = [];
  let current: MacroRegime | null = null;
  let start = '';
  for (let index = 0; index < states.length; index += 1) {
    const state = asRegime(states[index]);
    if (state === current) continue;
    if (current) {
      data.push([
        { xAxis: start, itemStyle: { color: MACRO_REGIMES[current].bg } },
        { xAxis: dates[index - 1] },
      ]);
    }
    current = state;
    start = dates[index];
  }
  if (current) {
    data.push([
      { xAxis: start, itemStyle: { color: MACRO_REGIMES[current].bg } },
      { xAxis: dates[dates.length - 1] },
    ]);
  }
  return data;
}

function longestAreaData(episode: LongestEpisode | null) {
  if (!episode) return [];
  return [
    [
      {
        xAxis: episode.start,
        itemStyle: {
          color: 'transparent',
          borderColor: '#cf1322',
          borderWidth: 1,
          borderType: 'dashed',
        },
        label: {
          show: true,
          formatter: episode.label,
          position: 'insideTop',
          color: '#cf1322',
          fontSize: 10,
        },
      },
      { xAxis: episode.end },
    ],
  ];
}

function fmtPct(value: number | null): string {
  if (value == null || !Number.isFinite(value)) return '—';
  const sign = value > 0 ? '+' : '';
  return `${sign}${value.toFixed(1)}%`;
}

function stateLabel(value: string | null): string {
  if (value === 'attack') return '进攻';
  if (value === 'defense') return '防御';
  if (value === 'cash') return '空仓';
  return '—';
}

function fmtWeight(value: number | null): string {
  return value == null ? '—' : `${(value * 100).toFixed(1)}%`;
}

function fmtReturn(value: number | null): string {
  if (value == null || !Number.isFinite(value)) return '—';
  const pct = value * 100;
  const sign = pct > 0 ? '+' : '';
  return `${sign}${pct.toFixed(2)}%`;
}

function fmtContribution(value: number | null): string {
  if (value == null || !Number.isFinite(value)) return '—';
  const pp = value * 100;
  const sign = pp > 0 ? '+' : '';
  return `${sign}${pp.toFixed(2)}pp`;
}

function escapeHtml(value: string): string {
  return value.replace(/[&<>"']/g, (char) => {
    const map: Record<string, string> = {
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      '"': '&quot;',
      "'": '&#39;',
    };
    return map[char] ?? char;
  });
}

function holdingRows(win: WindowData, index: number): string {
  const holdings = win.holdings[index] ?? [];
  if (!holdings.length) return '<div class="market-lesson-tooltip__empty">空仓</div>';
  return holdings
    .map(([code, weight, dayReturn, contribution]) => {
      const name = win.names[code] ?? code;
      const color =
        dayReturn == null
          ? 'var(--pentad-text-secondary)'
          : dayReturn >= 0
            ? 'var(--pentad-up)'
            : 'var(--pentad-down)';
      return [
        '<div class="market-lesson-tooltip__holding">',
        `<span class="market-lesson-tooltip__holding-name">${escapeHtml(code)} ${escapeHtml(name)}</span>`,
        `<span class="market-lesson-tooltip__holding-weight">${fmtWeight(weight)}</span>`,
        `<span class="market-lesson-tooltip__holding-change" style="color:${color}">${fmtReturn(dayReturn)}</span>`,
        `<span class="market-lesson-tooltip__holding-contrib">${fmtContribution(contribution)}</span>`,
        '</div>',
      ].join('');
    })
    .join('');
}

function tooltipHtml(win: WindowData, index: number): string {
  const day = win.dates[index];
  const state = asRegime(win.states[index]);
  const meta = state ? MACRO_REGIMES[state] : null;
  const close = win.close[index];
  const ma = win.ma250[index];
  const breadth = win.breadth60[index];
  const risk = win.risk_condition[index];
  const portfolio = stateLabel(win.portfolio_state[index]);
  const cash = win.cash_weight[index];
  const reason = win.reason_text[index];
  const rows = win.series
    .filter((series) => series.key !== 'hs300')
    .map((series) => {
      const value = series.values[index];
      const change = value == null ? null : value - 100;
      return [
        '<div class="market-lesson-tooltip__row">',
        `<span class="market-lesson-tooltip__swatch" style="background:${series.color}"></span>`,
        `<span>${series.name}</span>`,
        `<span class="market-lesson-tooltip__value">${value == null ? '—' : value.toFixed(1)}</span>`,
        `<span class="market-lesson-tooltip__pct">${fmtPct(change)}</span>`,
        '</div>',
      ].join('');
    })
    .join('');
  const cashText = cash == null || cash < 0.0001 ? '' : ` · 现金 ${fmtWeight(cash)}`;
  return [
    '<div class="market-lesson-tooltip">',
    `<div class="market-lesson-tooltip__head"><span>${day}</span><span class="market-lesson-tooltip__state">${meta?.label ?? '—'}</span></div>`,
    `<div class="market-lesson-tooltip__row"><span>沪深300</span><span class="market-lesson-tooltip__value">${close.toFixed(2)}</span></div>`,
    `<div class="market-lesson-tooltip__row"><span>MA250</span><span class="market-lesson-tooltip__value">${ma == null ? '—' : ma.toFixed(2)}</span></div>`,
    `<div class="market-lesson-tooltip__row"><span>breadth60</span><span class="market-lesson-tooltip__value">${breadth == null ? '—' : `${(breadth * 100).toFixed(1)}%`} / ${(win.threshold * 100).toFixed(0)}%</span></div>`,
    `<div class="market-lesson-tooltip__row"><span>风险条件</span><span class="market-lesson-tooltip__value" style="color:${risk ? 'var(--pentad-amber)' : 'var(--pentad-text-secondary)'}">${risk ? '成立' : '不成立'}</span></div>`,
    `<div class="market-lesson-tooltip__row"><span>组合</span><span class="market-lesson-tooltip__value">${portfolio} · ${win.is_rebalance[index] ? '调仓日' : '持有'}${cashText}</span></div>`,
    reason ? `<div class="market-lesson-tooltip__reason">${escapeHtml(reason)}</div>` : '',
    rows,
    '<div class="market-lesson-tooltip__section">全天候持仓（收盘后）</div>',
    holdingRows(win, index),
    '</div>',
  ].join('');
}

function buildOption(win: WindowData, isMobile: boolean): EChartsOption {
  const hasZoom = win.key === KEY_LONG;
  const base = win.close[0] || 1;
  const ohlc = win.ohlc.map(([open, close, low, high]) => [
    (open / base) * 100,
    (close / base) * 100,
    (low / base) * 100,
    (high / base) * 100,
  ]);
  const ma250 = win.ma250.map((value) => (value == null ? null : (value / base) * 100));
  const lineSeries = win.series.filter((series) => series.key !== 'hs300');
  const areaData = regimeAreaData(win.dates, win.states);
  const longestData = longestAreaData(win.longest_episode);
  const values: number[] = [
    ...ohlc.flat(),
    ...ma250.filter((value): value is number => value != null),
    ...lineSeries.flatMap((series) =>
      series.values.filter((value): value is number => value != null && Number.isFinite(value)),
    ),
  ];
  const low = Math.min(...values);
  const high = Math.max(...values);
  const padding = Math.max((high - low) * 0.06, 2);
  const yMin = Math.floor((low - padding) / 5) * 5;
  const yMax = Math.ceil((high + padding) / 5) * 5;
  const dateLabel = (value: string) => (hasZoom ? value.slice(0, 7) : value.slice(5));

  return {
    animation: false,
    legend: {
      top: 0,
      data: ['沪深300 K线', 'MA250', ...lineSeries.map((series) => series.name)],
      textStyle: { color: '#595959', fontSize: 11 },
      itemWidth: 12,
      itemHeight: 8,
    },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'cross' },
      confine: true,
      backgroundColor: 'transparent',
      borderWidth: 0,
      padding: 0,
      extraCssText: 'box-shadow:none;',
      formatter: (params: unknown) => {
        const list = Array.isArray(params) ? params : [params];
        const first = list[0] as { dataIndex?: number } | undefined;
        return tooltipHtml(win, first?.dataIndex ?? 0);
      },
    },
    grid: {
      left: isMobile ? 46 : 56,
      right: isMobile ? 46 : 64,
      top: 52,
      bottom: hasZoom ? 64 : 48,
    },
    xAxis: {
      type: 'category',
      data: win.dates,
      boundaryGap: true,
      axisLabel: {
        fontSize: 10,
        color: '#8c8c8c',
        hideOverlap: true,
        formatter: dateLabel,
      },
      axisTick: { show: false },
      axisLine: { lineStyle: { color: '#d9d9d9' } },
    },
    yAxis: {
      type: 'value',
      min: yMin,
      max: yMax,
      axisLabel: { fontSize: 10, color: '#8c8c8c' },
      splitLine: { lineStyle: { color: '#f0f0f0' } },
    },
    dataZoom: [
      { type: 'inside', xAxisIndex: [0] },
      ...(hasZoom
        ? [
            {
              type: 'slider' as const,
              xAxisIndex: [0],
              bottom: 8,
              height: 14,
              showDetail: false,
            },
          ]
        : []),
    ],
    series: ([
      {
        name: '沪深300 K线',
        type: 'candlestick',
        data: ohlc,
        itemStyle: {
          color: '#cf1322',
          color0: '#3f8600',
          borderColor: '#cf1322',
          borderColor0: '#3f8600',
        },
        markArea: {
          silent: true,
          data: [...areaData, ...longestData],
        },
        markLine: {
          symbol: 'none',
          silent: true,
          data: [
            ...win.marks.map((mark) => ({
              name: mark.label,
              xAxis: mark.date,
              lineStyle: { color: mark.color, type: 'dashed' as const },
              label: {
                formatter: mark.label,
                position:
                  mark.position === 'bottom'
                    ? ('insideStartBottom' as const)
                    : ('insideEndTop' as const),
                rotate: 0,
                color: mark.color,
                fontSize: 10,
              },
            })),
            ...win.regime_switches
              .filter((item) => !win.marks.some((mark) => mark.date === item.date))
              .map((item) => ({
                name: item.type === 'bear' ? '转熊' : '转牛',
                xAxis: item.date,
                lineStyle: {
                  color: item.type === 'bear' ? '#cf1322' : '#1677ff',
                  type: 'dashed' as const,
                  width: 0.8,
                  opacity: 0.28,
                },
                label: { show: false },
                silent: true,
              })),
          ],
        },
      },
      {
        name: 'MA250',
        type: 'line',
        data: ma250,
        symbol: 'none',
        connectNulls: true,
        lineStyle: { width: 1, color: '#8c8c8c', type: 'dashed' },
        tooltip: {
          valueFormatter: (value: unknown) =>
            value == null ? '—' : Number(value).toFixed(1),
        },
      },
      ...lineSeries.map((series) => ({
        name: series.name,
        type: 'line' as const,
        data: series.values,
        symbol: 'none' as const,
        connectNulls: true,
        lineStyle: {
          width: series.key === 'hs300' ? 1.2 : 2,
          color: series.color,
          type: series.dashed ? ('dashed' as const) : ('solid' as const),
        },
        itemStyle: { color: series.color },
        endLabel: {
          show: true,
          formatter: () => {
            const last = series.values[series.values.length - 1];
            return last == null ? '' : last.toFixed(1);
          },
          color: '#595959',
          fontSize: 10,
        },
        tooltip: {
          valueFormatter: (value: unknown) => {
            if (value == null) return '—';
            const number = Number(value);
            return `${number.toFixed(1)}（${fmtPct(number - 100)}）`;
          },
        },
      })),
    ] as unknown) as EChartsOption['series'],
  };
}

export default function MarketLessonChart({ windowKey }: { windowKey: string }) {
  const win = DATA.windows[windowKey];
  const screens = Grid.useBreakpoint();
  const isMobile = !screens.md;
  const option = useMemo(() => buildOption(win, isMobile), [win, isMobile]);
  const height = isMobile ? (win.key === KEY_LONG ? 440 : 400) : win.key === KEY_LONG ? 480 : 440;

  return (
    <Space direction="vertical" size={10} style={{ display: 'flex', width: '100%', marginBottom: 20 }}>
      <Text strong style={{ fontSize: 15 }}>
        {win.title}
      </Text>
      <Row gutter={[12, 12]}>
        {win.stats.map((stat) => (
          <Col xs={12} md={6} key={stat.label}>
            <Card size="small">
              <Statistic title={stat.label} value={stat.value} valueStyle={{ fontSize: 20 }} />
              {stat.suffix && (
                <Text type="secondary" style={{ fontSize: 11 }}>
                  {stat.suffix}
                </Text>
              )}
            </Card>
          </Col>
        ))}
      </Row>
      <Text strong style={{ fontSize: 13 }}>
        {win.note}
      </Text>
      <ThemedECharts option={option} style={{ height }} notMerge />
      <Text type="secondary" style={{ fontSize: 12 }}>
        {win.caption}
      </Text>
    </Space>
  );
}
