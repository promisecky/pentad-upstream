import type { EChartsOption } from 'echarts';
import type { RecordsOverview, RecordsOverviewRow, RecordsPnlRow } from '@/api/types';
import { MACRO_REGIMES, MACRO_REGIME_ORDER, type MacroRegime } from '@/features/macro/regime';
import type { DangerEpisode } from './recordsDanger';

const STRATEGY_COLOR = '#fa8c16';
const BENCHMARK_COLOR = '#722ed1';
const MA_COLOR = '#ad6800';
const BREADTH_COLOR = '#13c2c2';
const DD_COLOR = '#cf1322';

const STATE_LABEL: Record<string, string> = { attack: '进攻', defense: '防御', cash: '空仓' };

export function regimeOf(row: RecordsOverviewRow): MacroRegime | null {
  if (row.hs300_close == null || row.hs300_ma250 == null || row.breadth60 == null) return null;
  const threshold = row.breadth_threshold ?? 0.3;
  const above = row.hs300_close >= row.hs300_ma250;
  const breadthOk = row.breadth60 >= threshold;
  if (above) return breadthOk ? 'normal' : 'sentiment';
  return breadthOk ? 'recovery' : 'danger';
}

function pctText(value: number | null | undefined, digits = 2): string {
  return value == null || !Number.isFinite(value) ? '—' : `${(value * 100).toFixed(digits)}%`;
}

function signedPctText(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '—';
  return `${value > 0 ? '+' : ''}${(value * 100).toFixed(2)}%`;
}

function signedPpText(value: number | null | undefined): string {
  const text = signedPctText(value);
  return text === '—' ? text : text.replace('%', 'pp');
}

function toneClass(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value) || value === 0) return 'records-tooltip__muted';
  return value > 0 ? 'records-tooltip__up' : 'records-tooltip__down';
}

function escapeHtml(value: string): string {
  return value.replace(
    /[&<>"']/g,
    (char) =>
      ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char] ?? char,
  );
}

function metricHtml(label: string, value: string, tone = ''): string {
  return (
    `<div class="records-tooltip__metric">` +
    `<span class="records-tooltip__label">${label}</span>` +
    `<span class="records-tooltip__value ${tone}">${value}</span>` +
    `</div>`
  );
}

function contributionHtml(row: RecordsPnlRow): string {
  const name = escapeHtml(row.name ?? row.code);
  return (
    `<div class="records-tooltip__contrib">` +
    `<div class="records-tooltip__identity">` +
    `<span class="records-tooltip__name" title="${name}">${name}</span>` +
    `<span class="records-tooltip__code">${escapeHtml(row.code)}</span>` +
    `</div>` +
    `<span class="records-tooltip__num">${pctText(row.weight_start, 1)}</span>` +
    `<span class="records-tooltip__num ${toneClass(row.day_return)}">${signedPctText(row.day_return)}</span>` +
    `<span class="records-tooltip__num ${toneClass(row.contribution)}">${signedPpText(row.contribution)}</span>` +
    `</div>`
  );
}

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

function tooltipHtml(rows: RecordsOverviewRow[], index: number): string {
  const row = rows[index];
  if (!row) return '';
  const regime = regimeOf(row);
  const regimeMeta = regime ? MACRO_REGIMES[regime] : null;
  const stateColor =
    row.state === 'defense'
      ? 'var(--pentad-amber)'
      : row.state === 'attack'
        ? 'var(--pentad-up)'
        : 'var(--pentad-muted)';
  const pnl = [...(row.pnl ?? [])].sort(
    (left, right) => Math.abs(right.contribution) - Math.abs(left.contribution),
  );
  const metrics = [
    metricHtml('净值', row.nav.toFixed(4)),
    metricHtml('当日收益', signedPctText(row.day_return), toneClass(row.day_return)),
    metricHtml('本段收益', signedPctText(row.segment_return), toneClass(row.segment_return)),
    metricHtml('回撤', signedPctText(row.drawdown), toneClass(row.drawdown)),
    metricHtml('收盘持仓', `${row.positions_count} 只`),
    metricHtml('现金', pctText(row.cash_weight, 2)),
  ];
  if (row.is_rebalance && row.closed_segment_return != null) {
    metrics.splice(3, 0, metricHtml('上段收益', signedPctText(row.closed_segment_return), toneClass(row.closed_segment_return)));
  }
  return [
    `<div class="records-tooltip">`,
    `<div class="records-tooltip__head">`,
    `<div><span class="records-tooltip__date">${escapeHtml(row.date)}</span>` +
      `<span class="records-tooltip__state" style="color:${stateColor}">${STATE_LABEL[row.state] ?? escapeHtml(row.state)}</span></div>`,
    regimeMeta
      ? `<span class="records-tooltip__regime" style="color:${regimeMeta.color}">${regimeMeta.label}</span>`
      : '',
    `</div>`,
    `<div class="records-tooltip__metrics">${metrics.join('')}</div>`,
    `<div class="records-tooltip__section">`,
    `<span>盘前持仓 · 当日贡献</span>`,
    `<span class="records-tooltip__section-total">合计 <span class="${toneClass(row.day_return)}">${signedPctText(row.day_return)}</span></span>`,
    `</div>`,
    pnl.length
      ? `<div class="records-tooltip__columns"><span>标的</span><span>权重</span><span>涨跌</span><span>贡献</span></div>` +
        pnl.map(contributionHtml).join('')
      : `<div class="records-tooltip__empty">空仓，无 ETF 贡献</div>`,
    `<div class="records-tooltip__footer">`,
    `广度 ${pctText(row.breadth60)} / 阈值 ${pctText(row.breadth_threshold)} · ` +
      `沪深300 ${row.hs300_close == null ? '—' : row.hs300_close.toFixed(2)} / MA250 ${row.hs300_ma250 == null ? '—' : row.hs300_ma250.toFixed(2)}`,
    `<div class="records-tooltip__hint">点击查看当日持仓、归因与成交</div>`,
    `</div>`,
    `</div>`,
  ].join('');
}

/** 记录页走势：宏观四象限背景 + 全天候/沪深300 净值 + 回撤。 */
export function buildRecordsChartOption(
  data: RecordsOverview,
  isMobile = false,
  dangerEpisodes: DangerEpisode[] = [],
): EChartsOption | null {
  const rows = data.rows;
  if (rows.length < 2) return null;
  const axisFont = isMobile ? 9 : 10;
  const dates = rows.map((row) => row.date);
  const regimes = rows.map(regimeOf);
  const firstNav = data.start_nav ?? rows[0].nav;
  const thresholdPct = (rows.find((row) => row.breadth_threshold != null)?.breadth_threshold ?? 0.3) * 100;

  const navPct = rows.map((row) => (firstNav ? Number(((row.nav / firstNav - 1) * 100).toFixed(2)) : null));
  const hs300Pct = rows.map((row) =>
    row.hs300_nav == null ? null : Number(((row.hs300_nav - 1) * 100).toFixed(2)),
  );
  const maGap = rows.map((row) =>
    row.hs300_close != null && row.hs300_ma250
      ? Number(((row.hs300_close / row.hs300_ma250 - 1) * 100).toFixed(2))
      : null,
  );
  const breadth = rows.map((row) =>
    row.breadth60 == null ? null : Number((row.breadth60 * 100).toFixed(2)),
  );
  const strategyDrawdown = rows.map((row) =>
    row.drawdown == null ? null : Number((row.drawdown * 100).toFixed(2)),
  );
  const hs300Drawdown = rows.map((row) =>
    row.hs300_drawdown == null ? null : Number((row.hs300_drawdown * 100).toFixed(2)),
  );

  const areaByRegime: Record<MacroRegime, AreaRange[]> = {
    danger: [],
    sentiment: [],
    recovery: [],
    normal: [],
  };
  for (const key of MACRO_REGIME_ORDER) {
    areaByRegime[key] = rangesFromFlags(
      dates,
      regimes.map((regime) => regime === key),
      MACRO_REGIMES[key].bg,
    );
  }
  const backgroundAreas = MACRO_REGIME_ORDER.flatMap((key) => areaByRegime[key]);

  const dangerLabelPool = dangerEpisodes.filter((episode) => episode.days >= 10);
  const dangerLabelLimit = isMobile ? 2 : 3;
  const dangerLabelGap = Math.max(
    10,
    Math.round(rows.length * (isMobile ? 0.10 : 0.05)),
  );
  const pickedDangerLabels: DangerEpisode[] = [];
  for (const episode of [...dangerLabelPool].sort((left, right) => right.days - left.days)) {
    if (pickedDangerLabels.length >= dangerLabelLimit) break;
    const tooClose = pickedDangerLabels.some(
      (other) =>
        episode.endIndex + dangerLabelGap >= other.startIndex &&
        other.endIndex + dangerLabelGap >= episode.startIndex,
    );
    if (!tooClose) pickedDangerLabels.push(episode);
  }
  const dangerLabels = new Set(
    pickedDangerLabels.map((episode) => `${episode.startDate}-${episode.endDate}`),
  );
  const dangerAreas = dangerEpisodes.map((episode) => {
    const areaEnd = dates[Math.min(episode.endIndex + 1, dates.length - 1)] ?? episode.endDate;
    const drop =
      episode.hs300Drawdown == null
        ? '—'
        : `${Math.abs(episode.hs300Drawdown) < 0.0005 ? '0.0' : (episode.hs300Drawdown * 100).toFixed(1)}%`;
    const text = `${episode.partialStart ? '≥' : ''}${episode.days}日${episode.ongoing ? '+' : ''} · ${drop}`;
    return [
      {
        xAxis: episode.startDate,
        itemStyle: {
          color: 'transparent',
          borderColor: MACRO_REGIMES.danger.color,
          borderWidth: 1,
          borderType: 'dashed' as const,
        },
        label: {
          show: dangerLabels.has(`${episode.startDate}-${episode.endDate}`),
          formatter: text,
          position: 'insideTop' as const,
          color: '#fff',
          backgroundColor: 'rgba(207,19,34,0.88)',
          padding: [2, 4],
          borderRadius: 3,
          fontSize: isMobile ? 8 : 10,
          fontWeight: 600 as const,
          distance: 2,
        },
      },
      { xAxis: areaEnd },
    ];
  });

  const stateChanges: Array<Record<string, unknown>> = [];
  for (let i = 1; i < rows.length; i += 1) {
    if (rows[i].state === rows[i - 1].state) continue;
    const next = rows[i].state;
    const color = next === 'defense' ? '#fa8c16' : next === 'cash' ? '#cf1322' : '#389e0d';
    stateChanges.push({
      xAxis: rows[i].date,
      lineStyle: { color, type: 'dashed', width: 1 },
      label: { show: false },
      emphasis: {
        label: { show: true, formatter: STATE_LABEL[next] ?? next, color, fontSize: 10 },
      },
    });
  }
  const maxAbs = Math.max(
    10,
    Math.ceil(
      Math.max(...[...maGap, ...rows.map((row) => (row.breadth60 == null ? 0 : (row.breadth60 - (row.breadth_threshold ?? 0.3)) * 100))].map((value) => Math.abs(value ?? 0)), 0,
      10) / 10,
    ) * 10,
  );

  const backgroundSeries = [0, 1, 2].map((gridIndex) => ({
    name: `regime-${gridIndex}`,
    type: 'line' as const,
    xAxisIndex: gridIndex,
    yAxisIndex: gridIndex === 0 ? 0 : gridIndex === 1 ? 2 : 3,
    data: [],
    silent: true,
    z: 0,
    symbol: 'none',
    lineStyle: { width: 0 },
    markArea: { silent: true, data: backgroundAreas },
  }));

  return {
    animation: false,
    tooltip: {
      trigger: 'axis',
      confine: true,
      axisPointer: { type: 'line' },
      backgroundColor: 'transparent',
      borderWidth: 0,
      padding: 0,
      textStyle: { color: 'var(--pentad-text)', fontSize: 12 },
      extraCssText: 'box-shadow:none;',
      formatter: (params: unknown) => {
        const index = (params as Array<{ dataIndex?: number }>).find(
          (item) => typeof item.dataIndex === 'number',
        )?.dataIndex;
        return index == null ? '' : tooltipHtml(rows, index);
      },
    },
    legend: {
      top: 0,
      left: 'center',
      itemGap: isMobile ? 6 : 10,
      itemWidth: isMobile ? 8 : 10,
      itemHeight: isMobile ? 7 : 8,
      textStyle: { fontSize: isMobile ? 9 : 10, color: '#8c8c8c' },
      data: ['全天候策略', '沪深300', 'MA250偏离', 'breadth60'],
    },
    axisPointer: { link: [{ xAxisIndex: 'all' }] },
    grid: [
      { left: isMobile ? 38 : 64, right: isMobile ? 42 : 64, top: 34, height: '24%' },
      { left: isMobile ? 38 : 64, right: isMobile ? 42 : 64, top: '40%', height: '28%' },
      { left: isMobile ? 38 : 64, right: isMobile ? 42 : 64, top: '75%', height: '12%' },
    ],
    xAxis: [
      {
        type: 'category',
        data: dates,
        gridIndex: 0,
        boundaryGap: false,
        axisLabel: { show: false },
        axisLine: { lineStyle: { color: '#d9d9d9' } },
      },
      {
        type: 'category',
        data: dates,
        gridIndex: 1,
        boundaryGap: false,
        axisLabel: { show: false },
        axisLine: { lineStyle: { color: '#d9d9d9' } },
      },
      {
        type: 'category',
        data: dates,
        gridIndex: 2,
        boundaryGap: false,
        axisLabel: { fontSize: axisFont, color: '#8c8c8c', hideOverlap: true },
        axisLine: { lineStyle: { color: '#d9d9d9' } },
      },
    ],
    yAxis: [
      {
        gridIndex: 0,
        type: 'value',
        min: -maxAbs,
        max: maxAbs,
        axisLabel: { fontSize: axisFont, color: MA_COLOR, formatter: '{value}%' },
        splitLine: { lineStyle: { color: '#f0f0f0' } },
      },
      {
        gridIndex: 0,
        type: 'value',
        min: thresholdPct - 70,
        max: thresholdPct + 70,
        interval: 20,
        position: 'right',
        axisLabel: {
          fontSize: axisFont,
          color: BREADTH_COLOR,
          formatter: (value: number) => (value < 0 || value > 100 ? '' : `${value}%`),
        },
        splitLine: { show: false },
      },
      {
        gridIndex: 1,
        type: 'value',
        axisLabel: { fontSize: axisFont, color: '#8c8c8c', formatter: '{value}%' },
        splitLine: { lineStyle: { color: '#f0f0f0' } },
      },
      {
        gridIndex: 2,
        type: 'value',
        axisLabel: { fontSize: axisFont, color: '#8c8c8c', formatter: '{value}%' },
        splitLine: { lineStyle: { color: '#f5f5f5' } },
      },
    ],
    dataZoom: [
      { type: 'inside', xAxisIndex: [0, 1, 2], start: 0, end: 100 },
      { type: 'slider', xAxisIndex: [0, 1, 2], bottom: 4, height: isMobile ? 14 : 18 },
    ],
    series: [
      {
        name: 'MA250偏离',
        type: 'line',
        xAxisIndex: 0,
        yAxisIndex: 0,
        showSymbol: false,
        connectNulls: false,
        data: maGap,
        lineStyle: { width: 1.5, color: MA_COLOR },
        itemStyle: { color: MA_COLOR },
        z: 3,
        markLine: {
          silent: true,
          symbol: 'none',
          data: [
            {
              yAxis: 0,
              lineStyle: { color: '#8c8c8c', type: 'dashed', width: 1 },
              label: { show: false },
            },
          ],
        },
      },
      {
        name: 'breadth60',
        type: 'line',
        xAxisIndex: 0,
        yAxisIndex: 1,
        showSymbol: false,
        connectNulls: false,
        data: breadth,
        lineStyle: { width: 1.5, color: BREADTH_COLOR },
        itemStyle: { color: BREADTH_COLOR },
        z: 3,
        markLine: {
          silent: true,
          symbol: 'none',
          label: {
            position: 'end',
            formatter: `${thresholdPct.toFixed(0)}%`,
            color: BREADTH_COLOR,
            fontSize: 10,
          },
          lineStyle: { color: BREADTH_COLOR, type: 'dashed', width: 1 },
          data: [{ yAxis: thresholdPct }],
        },
      },
      {
        name: '全天候策略',
        type: 'line',
        xAxisIndex: 1,
        yAxisIndex: 2,
        showSymbol: false,
        connectNulls: false,
        data: navPct,
        lineStyle: { width: 2, color: STRATEGY_COLOR },
        itemStyle: { color: STRATEGY_COLOR },
        z: 4,
        markLine: {
          silent: true,
          symbol: 'none',
          data: stateChanges,
        },
      },
      {
        name: '沪深300',
        type: 'line',
        xAxisIndex: 1,
        yAxisIndex: 2,
        showSymbol: false,
        connectNulls: false,
        data: hs300Pct,
        lineStyle: { width: 1.5, color: BENCHMARK_COLOR },
        itemStyle: { color: BENCHMARK_COLOR },
        z: 3,
      },
      {
        name: '策略回撤',
        type: 'line',
        xAxisIndex: 2,
        yAxisIndex: 3,
        showSymbol: false,
        connectNulls: false,
        data: strategyDrawdown,
        lineStyle: { width: 1.5, color: DD_COLOR },
        itemStyle: { color: DD_COLOR },
        areaStyle: { color: 'rgba(207,19,34,0.08)' },
        z: 3,
      },
      {
        name: '沪深300回撤',
        type: 'line',
        xAxisIndex: 2,
        yAxisIndex: 3,
        showSymbol: false,
        connectNulls: false,
        data: hs300Drawdown,
        lineStyle: { width: 1, color: '#8c8c8c', type: 'dashed' },
        itemStyle: { color: '#8c8c8c' },
        z: 2,
      },
      ...backgroundSeries,
      {
        name: '危险区间标注',
        type: 'line',
        xAxisIndex: 0,
        yAxisIndex: 0,
        data: [],
        silent: true,
        symbol: 'none',
        z: 5,
        markArea: { silent: true, data: dangerAreas },
      },
    ],
  } as EChartsOption;
}
