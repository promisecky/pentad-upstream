import type { EChartsOption } from 'echarts';
import type {
  StrategyCompare,
  StrategyCompareDay,
  StrategyCompareMacro,
  StrategyEntityEvent,
  StrategyIdKey,
} from '../../api/types';

export const STRATEGY_META: Record<StrategyIdKey, { label: string; color: string }> = {
  core: { label: '原始策略', color: '#cf1322' },
  gated: { label: '年线限制', color: '#1677ff' },
  defense: { label: '策略+防御', color: '#fa8c16' },
};

const BENCHMARK = { label: '沪深300', color: '#722ed1' };
const MACRO_MA = { label: 'MA250偏离', color: '#ad6800' };
const MACRO_BREADTH = { label: 'breadth60', color: '#13c2c2' };

type Regime = 'good' | 'ma' | 'breadth' | 'both';

const REGIME_COLORS: Record<Regime, string> = {
  good: 'rgba(82, 196, 26, 0.06)',
  ma: 'rgba(250, 140, 22, 0.10)',
  breadth: 'rgba(22, 119, 255, 0.08)',
  both: 'rgba(207, 19, 34, 0.11)',
};

function navPct(value: number | null | undefined): number | null {
  return value == null ? null : Number(((value - 1) * 100).toFixed(2));
}

function drawdownPct(value: number | null | undefined): number | null {
  return value == null ? null : Number((value * 100).toFixed(2));
}

function drawdownFromNav(nav: Array<number | null>): Array<number | null> {
  let peak: number | null = null;
  return nav.map((value) => {
    if (value == null) return null;
    peak = peak == null ? value : Math.max(peak, value);
    return Number(((value / peak - 1) * 100).toFixed(2));
  });
}

function pctText(value: number | null | undefined): string {
  return value == null || !Number.isFinite(value) ? '—' : `${value.toFixed(2)}%`;
}

function plainPct(value: number | null | undefined): string {
  return value == null || !Number.isFinite(value) ? '—' : `${(value * 100).toFixed(2)}%`;
}

function signedPct(value: number | null | undefined): string {
  return value == null || !Number.isFinite(value) ? '—' : `${value > 0 ? '+' : ''}${(value * 100).toFixed(2)}%`;
}

function num(value: number | null | undefined): string {
  return value == null || !Number.isFinite(value) ? '—' : value.toFixed(2);
}

function maGap(macro: StrategyCompareMacro | null): number | null {
  if (!macro || macro.hs300_close == null || !macro.hs300_ma250) return null;
  return macro.hs300_close / macro.hs300_ma250 - 1;
}

function regimeOf(macro: StrategyCompareMacro | null): Regime | null {
  if (!macro) return null;
  const maBad = Boolean(macro.hs300_below_ma250);
  const breadthBad = macro.breadth60 != null && macro.breadth60 < (macro.breadth_threshold ?? 0.3);
  if (maBad && breadthBad) return 'both';
  if (maBad) return 'ma';
  if (breadthBad) return 'breadth';
  return 'good';
}

function stateBadge(strategyId: StrategyIdKey, state: StrategyCompareDay['state'] | null | undefined): string {
  if (strategyId === 'core') return '<span style="color:var(--pentad-down)">正常</span>';
  if (strategyId === 'gated') {
    return state === 'cash' ? '<span style="color:var(--pentad-up)">空仓</span>' : '<span style="color:var(--pentad-down)">执行</span>';
  }
  return state === 'defense' ? '<span style="color:var(--pentad-amber)">防御中</span>' : '<span style="color:var(--pentad-down)">正常</span>';
}

function triggerDate(reason: string | null | undefined): string {
  if (!reason) return '—';
  const matched = /^(?:defense_trigger|defense_node)=(.+)$/.exec(reason);
  return matched ? matched[1] : reason;
}

function eventStyle(event: StrategyEntityEvent): { label: string; color: string } {
  switch (event.event_type) {
    case 'defense_trigger':
      return { label: '防御触发', color: '#fa8c16' };
    case 'defense_recover':
      return { label: '防御恢复', color: '#1677ff' };
    case 'gate_cash':
      return { label: '年线空仓', color: '#cf1322' };
    case 'gate_reopen':
      return { label: '年线恢复', color: '#1677ff' };
    default:
      return { label: event.event_type, color: '#8c8c8c' };
  }
}

function eventMarks(events: StrategyEntityEvent[], dateSet: Set<string>) {
  return events
    .filter((event) => dateSet.has(event.event_date.slice(0, 10)))
    .map((event) => {
      const style = eventStyle(event);
      return {
        xAxis: event.event_date.slice(0, 10),
        // 事件密集时标签会互相遮挡；线条保留，具体事件看交易记录页。
        label: { show: false },
        lineStyle: { color: style.color, type: 'dashed', width: 1 },
        emphasis: { label: { show: true, formatter: style.label, color: style.color, fontSize: 10 } },
      };
    });
}

type AreaRange = [{ xAxis: string; itemStyle: { color: string } }, { xAxis: string }];

/** 连续 true 的日期合并成一段 markArea。 */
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

interface TooltipParam {
  dataIndex: number;
  axisValue: string;
}

function pctSpan(text: string, value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value) || value === 0) return text;
  return `<span style="color:${value > 0 ? 'var(--pentad-up)' : 'var(--pentad-down)'}">${text}</span>`;
}

function tooltipHtml(data: StrategyCompare, index: number): string {
  const date = data.dates[index] ?? '';
  const macro = data.macro?.[index] ?? null;
  const names = data.names ?? {};
  const gap = maGap(macro);
  const lines: string[] = [
    `<div style="font-size:13px;font-weight:600;line-height:20px">${date}</div>`,
    macro
      ? `<div style="color:var(--pentad-muted);font-size:11px;line-height:17px">沪深300 ${macro.hs300_below_ma250 ? '下方' : '上方'} ${num(macro.hs300_close)} / MA250 ${num(macro.hs300_ma250)}（偏离 ${signedPct(gap)}） · breadth60 ${plainPct(macro.breadth60)} / 阈值 ${plainPct(macro.breadth_threshold)} · ${macro.risk_condition ? '风险条件成立' : '风险条件不成立'}</div>`
      : '<div style="color:var(--pentad-muted);font-size:11px">宏观数据 —</div>',
  ];

  const cell = (content: string, align: 'left' | 'right' = 'right'): string =>
    `<td style="padding:3px 6px;border-bottom:1px solid rgba(128,128,128,0.18);vertical-align:top;text-align:${align}">${content}</td>`;
  const head = (content: string, align: 'left' | 'right' = 'left'): string =>
    `<th style="padding:2px 6px;border-bottom:1px solid rgba(128,128,128,0.35);text-align:${align};font-weight:600;white-space:nowrap">${content}</th>`;
  const label = (content: string): string =>
    `<td style="padding:3px 6px;border-bottom:1px solid rgba(128,128,128,0.18);vertical-align:top;color:var(--pentad-muted);white-space:nowrap">${content}</td>`;

  const strategyDays = data.strategies.map((strategy) => {
    const day = strategy.days?.[index];
    const state = day?.state ?? null;
    const holdings = day?.holdings ?? [];
    const note =
      strategy.strategy_id === 'gated' && state !== 'cash'
        ? 'MA250 上方，沿用原始策略持仓'
        : strategy.strategy_id === 'defense' && state !== 'defense'
          ? '未触发防御，沿用原始策略持仓'
          : null;
    let holdingsHtml = '';
    if (state === 'cash') {
      holdingsHtml =
        '<div>现金 100%</div><div style="color:var(--pentad-muted)">MA250 下方，不持有 ETF</div>';
    } else if (holdings.length === 0) {
      holdingsHtml = '<span style="color:var(--pentad-muted)">空仓 / 无持仓</span>';
    } else {
      const items = holdings
        .map(
          (holding) =>
            '<div style="display:grid;grid-template-columns:minmax(0,1fr) auto auto;column-gap:6px;line-height:16px;white-space:nowrap">' +
            `<span style="overflow:hidden;text-overflow:ellipsis">${holding.code} ${names[holding.code] ?? ''}</span>` +
            `<b>${plainPct(holding.weight)}</b>` +
            `<span>${pctSpan(signedPct(holding.pct), holding.pct)}</span>` +
            '</div>',
        )
        .join('');
      holdingsHtml = `${note ? `<div style="color:var(--pentad-muted)">${note}</div>` : ''}${items}`;
    }
    return {
      strategy,
      state,
      holdings,
      stateHtml: stateBadge(strategy.strategy_id, state),
      cumulative: pctSpan(pctText(navPct(strategy.nav[index])), navPct(strategy.nav[index])),
      drawdown: pctSpan(signedPct(strategy.drawdown[index]), strategy.drawdown[index]),
      today: pctSpan(signedPct(day?.nav_day_return), day?.nav_day_return),
      weighted: pctSpan(signedPct(day?.day_return), day?.day_return),
      holdingsHtml,
    };
  });

  const benchmarkNav = navPct(data.benchmark.nav[index]);
  const benchmarkDrawdown = drawdownFromNav(data.benchmark.nav)[index];
  lines.push(
    `<div style="color:var(--pentad-muted);font-size:11px;line-height:17px"><span style="color:${BENCHMARK.color}">●</span> ${BENCHMARK.label} 累计 ${pctSpan(pctText(benchmarkNav), benchmarkNav)} · 回撤 ${pctSpan(pctText(benchmarkDrawdown), benchmarkDrawdown)}</div>`,
  );

  const columns = strategyDays.map(
    (row) =>
      `<span style="color:${STRATEGY_META[row.strategy.strategy_id].color}">●</span> ${STRATEGY_META[row.strategy.strategy_id].label}`,
  );
  const table: string[] = [
    '<table style="border-collapse:collapse;font-size:11px;line-height:17px;width:100%;table-layout:fixed;margin-top:6px">',
    `<colgroup><col style="width:62px">${strategyDays.map(() => '<col>').join('')}</colgroup>`,
    `<thead><tr>${head('指标')}${columns.map((column) => head(column)).join('')}</tr></thead>`,
    '<tbody>',
    `<tr>${label('状态')}${strategyDays.map((row) => cell(row.stateHtml, 'left')).join('')}</tr>`,
    `<tr>${label('累计')}${strategyDays.map((row) => cell(row.cumulative)).join('')}</tr>`,
    `<tr>${label('回撤')}${strategyDays.map((row) => cell(row.drawdown)).join('')}</tr>`,
    `<tr>${label('今日')}${strategyDays.map((row) => cell(row.today)).join('')}</tr>`,
    `<tr>${label('持仓加权')}${strategyDays.map((row) => cell(row.weighted)).join('')}</tr>`,
    '</tbody></table>',
  ];
  lines.push(table.join(''));

  const holdingColumns = strategyDays
    .map((row) => {
      const meta = STRATEGY_META[row.strategy.strategy_id];
      return (
        `<div style="flex:1;min-width:0;padding:0 6px">` +
        `<div style="font-weight:600;color:${meta.color};font-size:11px;line-height:18px;white-space:nowrap">● ${meta.label}</div>` +
        `<div style="font-size:10.5px;line-height:16px">${row.holdingsHtml}</div>` +
        '</div>'
      );
    })
    .join('');
  lines.push(`<div style="display:flex;margin-top:7px;padding-top:5px;border-top:1px solid rgba(128,128,128,0.18)"><div style="width:62px;flex:none"></div>${holdingColumns}</div>`);

  const defense = strategyDays.find((row) => row.strategy.strategy_id === 'defense');
  if (defense?.state === 'defense' && defense.holdings.length > 0) {
    const scores = defense.holdings
      .filter((holding) => holding.score != null)
      .sort((a, b) => (b.score ?? 0) - (a.score ?? 0))
      .map((holding) => `${holding.code} ${num(holding.score)}`)
      .join(' · ');
    lines.push(
      '<div style="margin-top:6px;padding-top:5px;border-top:1px solid rgba(128,128,128,0.18);color:var(--pentad-muted);font-size:10px;line-height:15px">' +
        `<b>防御说明</b> · 触发 ${triggerDate(defense.strategy.days?.[index]?.state_reason)} · 条件 breadth60 &lt; 30% 且沪深300 &lt; MA250<br>` +
        `选择：硬底线 → 防御分 → 相关性≤0.8 → top3${scores ? ` · 防御分 ${scores}` : ''}<br>` +
        '配置：40% 权益（权重 ∝ 1/60日波动）+ 60% 国债</div>',
    );
  }
  lines.push(
    '<div style="margin-top:5px;color:var(--pentad-muted);font-size:10px;line-height:15px">' +
      '组合今日按策略净值；持仓加权按 etf_daily 收盘价重算；防御篮子按触发日及以前的数据点时计算。</div>',
  );
  return `<div style="font-size:12px;line-height:18px;width:680px;max-width:100%">${lines.join('')}</div>`;
}

/**
 * 宏观 + 三策略 + 沪深300 同轴。
 * 上格宏观：MA250偏离（左轴）+ breadth60（右轴，30% 阈值）；
 * 中格累计净值；下格回撤。背景按四种宏观状态着色。
 */
export function buildCompareOption(data: StrategyCompare, compact = false): EChartsOption {
  const dates = data.dates;
  const dateSet = new Set(dates);
  const macro = data.macro ?? [];
  const regimes = macro.map(regimeOf);
  const series: Record<string, unknown>[] = [];

  // 背景四态：都正常=绿，仅 MA250 下方=橙，仅 breadth60<30%=蓝，两者都差=红。
  const regimeConfigs: Array<{ regime: Regime; name: string }> = [
    { regime: 'good', name: '都正常' },
    { regime: 'ma', name: '仅MA250下方' },
    { regime: 'breadth', name: '仅breadth60<30%' },
    { regime: 'both', name: '两者都差' },
  ];
  const gridTargets = [
    { xAxisIndex: 0, yAxisIndex: 0 },
    { xAxisIndex: 1, yAxisIndex: 2 },
    { xAxisIndex: 2, yAxisIndex: 3 },
  ];
  for (const gridTarget of gridTargets) {
    for (const config of regimeConfigs) {
      const ranges = rangesFromFlags(
        dates,
        regimes.map((regime) => regime === config.regime),
        REGIME_COLORS[config.regime],
      );
      if (ranges.length === 0) continue;
      series.push({
        name: `${config.name}-${gridTarget.xAxisIndex}`,
        type: 'line',
        ...gridTarget,
        data: [],
        silent: true,
        z: 0,
        symbol: 'none',
        lineStyle: { width: 0 },
        markArea: { silent: true, data: ranges },
      });
    }
  }

  // 上格宏观：MA250 偏离（左轴）与 breadth60（右轴）。
  series.push({
    name: MACRO_MA.label,
    type: 'line',
    xAxisIndex: 0,
    yAxisIndex: 0,
    showSymbol: false,
    connectNulls: false,
    data: macro.map((row) => {
      const gap = maGap(row);
      return gap == null ? null : Number((gap * 100).toFixed(2));
    }),
    lineStyle: { width: 1.5, color: MACRO_MA.color },
    itemStyle: { color: MACRO_MA.color },
    z: 3,
    markLine: {
      silent: true,
      symbol: 'none',
      data: [{ yAxis: 0, lineStyle: { color: '#8c8c8c', type: 'dashed', width: 1 }, label: { show: false } }],
    },
  });
  series.push({
    name: MACRO_BREADTH.label,
    type: 'line',
    xAxisIndex: 0,
    yAxisIndex: 1,
    showSymbol: false,
    connectNulls: false,
    data: macro.map((row) => (row?.breadth60 == null ? null : Number((row.breadth60 * 100).toFixed(2)))),
    lineStyle: { width: 1.5, color: MACRO_BREADTH.color },
    itemStyle: { color: MACRO_BREADTH.color },
    z: 3,
    markLine: {
      silent: true,
      symbol: 'none',
      data: [
        {
          yAxis: Number(((macro.find((row) => row?.breadth_threshold != null)?.breadth_threshold ?? 0.3) * 100).toFixed(2)),
          lineStyle: { color: MACRO_BREADTH.color, type: 'dashed', width: 1 },
          label: { show: false },
        },
      ],
    },
  });

  // 中格：三策略累计净值；下格：回撤。
  for (const strategy of data.strategies) {
    const meta = STRATEGY_META[strategy.strategy_id];
    series.push({
      name: meta.label,
      type: 'line',
      xAxisIndex: 1,
      yAxisIndex: 2,
      showSymbol: false,
      connectNulls: false,
      data: strategy.nav.map(navPct),
      lineStyle: { width: 2, color: meta.color },
      itemStyle: { color: meta.color },
      z: 3,
      markLine: {
        silent: true,
        symbol: 'none',
        data: eventMarks(strategy.events, dateSet),
      },
    });
    series.push({
      name: `${meta.label}·回撤`,
      type: 'line',
      xAxisIndex: 2,
      yAxisIndex: 3,
      showSymbol: false,
      connectNulls: false,
      data: strategy.drawdown.map(drawdownPct),
      lineStyle: { width: 1.5, color: meta.color },
      itemStyle: { color: meta.color },
      z: 2,
    });
  }

  series.push({
    name: BENCHMARK.label,
    type: 'line',
    xAxisIndex: 1,
    yAxisIndex: 2,
    showSymbol: false,
    connectNulls: false,
    data: data.benchmark.nav.map(navPct),
    lineStyle: { width: 1.5, color: BENCHMARK.color, type: 'dotted' },
    itemStyle: { color: BENCHMARK.color },
    z: 1,
  });
  series.push({
    name: `${BENCHMARK.label}·回撤`,
    type: 'line',
    xAxisIndex: 2,
    yAxisIndex: 3,
    showSymbol: false,
    connectNulls: false,
    data: drawdownFromNav(data.benchmark.nav),
    lineStyle: { width: 1, color: BENCHMARK.color, type: 'dotted' },
    itemStyle: { color: BENCHMARK.color },
    z: 1,
  });

  return {
    animation: false,
    axisPointer: {
      link: [{ xAxisIndex: 'all' }],
      label: { backgroundColor: '#6e7079' },
    },
    legend: {
      top: 0,
      type: compact ? 'scroll' : 'plain',
      left: compact ? 0 : 'center',
      right: compact ? 0 : undefined,
      itemWidth: compact ? 10 : 25,
      itemGap: compact ? 8 : 10,
      textStyle: { fontSize: compact ? 10 : 12 },
      // 回撤线沿用各自净值颜色，不再重复占用图例。
      data: [
        MACRO_MA.label,
        MACRO_BREADTH.label,
        ...data.strategies.map((strategy) => STRATEGY_META[strategy.strategy_id].label),
        BENCHMARK.label,
      ],
    },
    tooltip: {
      trigger: 'axis',
      confine: true,
      extraCssText: 'max-width:720px;max-height:75vh;overflow:auto;white-space:normal;',
      formatter: (raw: unknown): string => {
        const params = raw as TooltipParam[];
        const first = params[0];
        if (!first) return '';
        return tooltipHtml(data, first.dataIndex);
      },
    },
    grid: compact
      ? [
          { left: 46, right: 46, top: 44, height: '18%' },
          { left: 46, right: 18, top: '29%', height: '40%' },
          { left: 46, right: 18, top: '76%', height: '14%' },
        ]
      : [
          { left: 62, right: 58, top: 32, height: '17%' },
          { left: 62, right: 24, top: '26%', height: '42%' },
          { left: 62, right: 24, top: '75%', height: '14%' },
        ],
    xAxis: [
      {
        type: 'category',
        gridIndex: 0,
        data: dates,
        axisLabel: { show: false },
        axisTick: { show: false },
      },
      {
        type: 'category',
        gridIndex: 1,
        data: dates,
        axisLabel: { show: false },
        axisTick: { show: false },
      },
      {
        type: 'category',
        gridIndex: 2,
        data: dates,
        axisLabel: { color: '#8c8c8c', hideOverlap: true },
        axisTick: { show: true },
      },
    ],
    yAxis: [
      {
        type: 'value',
        gridIndex: 0,
        name: compact ? '' : 'MA250偏离',
        nameTextStyle: { color: MACRO_MA.color, fontSize: 11 },
        axisLabel: { formatter: '{value}%', color: MACRO_MA.color },
        splitLine: { lineStyle: { color: '#f5f5f5' } },
      },
      {
        type: 'value',
        gridIndex: 0,
        name: compact ? '' : 'breadth60',
        nameTextStyle: { color: MACRO_BREADTH.color, fontSize: 11 },
        min: 0,
        max: 100,
        axisLabel: { formatter: '{value}%', color: MACRO_BREADTH.color },
        splitLine: { show: false },
      },
      {
        type: 'value',
        gridIndex: 1,
        name: compact ? '' : '累计收益',
        axisLabel: { formatter: '{value}%', color: '#8c8c8c' },
        splitLine: { lineStyle: { color: '#f0f0f0' } },
      },
      {
        type: 'value',
        gridIndex: 2,
        name: compact ? '' : '回撤',
        nameTextStyle: { color: '#8c8c8c', fontSize: 11 },
        axisLabel: { formatter: '{value}%', color: '#8c8c8c' },
        splitLine: { lineStyle: { color: '#f5f5f5' } },
      },
    ],
    dataZoom: [
      { type: 'inside', xAxisIndex: [0, 1, 2] },
      { type: 'slider', xAxisIndex: [0, 1, 2], height: 18, bottom: 8 },
    ],
    series,
  } as EChartsOption;
}
