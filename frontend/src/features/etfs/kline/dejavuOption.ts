import type { EChartsOption } from 'echarts';
import type { DejavuPoint } from '@/api/types';

const RATIO_COLOR = '#1677ff';
const F5_COLOR = '#722ed1';
const HERD_AREA = 'rgba(217, 86, 76, 0.10)';

function stateLabel(point: DejavuPoint): string {
  if (point.pct_2y == null) return '历史不足，暂不判读';
  if (point.pct_2y > 0.9) {
    return '机构共振（共识态）：路径高度重演——需结合价格位置判读：'
      + '高位=派发端共振（回避），低位=吸筹/割肉耗尽（买入信号）';
  }
  if (point.pct_2y < 0.33) return '异质态：新路径新钱，赔率高但底脆';
  return '常态区间：无显著共识';
}

/** 路径重复度时序：ratio 细线 + f5 主线，红底=两年分位>90% 的羊群日。 */
export function buildDejavuOption(points: DejavuPoint[]): EChartsOption | null {
  if (points.length < 2) return null;
  const herdBands: Array<[number, number]> = [];
  let start: number | null = null;
  points.forEach((p, i) => {
    const herd = p.ratio != null && p.pct_2y != null && p.pct_2y > 0.9;
    if (herd && start == null) start = i;
    if ((!herd || i === points.length - 1) && start != null) {
      herdBands.push([start, herd ? i : i - 1]);
      start = null;
    }
  });

  return {
    animation: false,
    tooltip: {
      trigger: 'axis',
      formatter: (params: unknown) => {
        const item = (params as Array<{ axisValue: string | number; dataIndex: number }>)[0];
        const key = item ? String(item.axisValue).slice(0, 10) : '';
        const point = points.find((_, i) => i === item?.dataIndex) ?? points.find((p) => p.date === key);
        if (!point) return '';
        const pct = point.pct_2y == null ? '—' : `${(point.pct_2y * 100).toFixed(0)}%`;
        return [
          `<div style="font-weight:600;margin-bottom:2px">${point.date}</div>`,
          `当日重复度：${point.ratio == null ? "—（档案缺口）" : point.ratio.toFixed(3)}`,
          `5日中位(T-1)：${point.f5 == null ? '—' : point.f5.toFixed(3)}`,
          `两年分位：${pct}`,
          `<span style="color:${point.pct_2y != null && point.pct_2y > 0.9 ? '#d9564c' : '#8c8c8c'}">${stateLabel(point)}</span>`,
        ].join('<br/>');
      },
    },
    grid: { left: 52, right: 24, top: 30, bottom: 40 },
    xAxis: {
      type: 'time',
      axisLabel: { color: '#8c8c8c', hideOverlap: true },
    },
    yAxis: {
      axisLabel: { formatter: '{value}' },
      splitLine: { lineStyle: { type: 'dashed', opacity: 0.4 } },
    },
    series: [
      {
        name: '当日重复度',
        type: 'line',
        data: points.map((p) => [p.date, p.ratio == null ? null : Number(p.ratio.toFixed(4))]),
        symbol: 'none',
        lineStyle: { width: 1, color: RATIO_COLOR, opacity: 0.55 },
        markArea: herdBands.length
          ? {
              silent: true,
              itemStyle: { color: HERD_AREA },
              data: herdBands.map(([a, b]) => [{ xAxis: points[a].date }, { xAxis: points[b].date }]),
            }
          : undefined,
      },
      {
        name: '5日中位',
        type: 'line',
        data: points.map((p) => [p.date, p.f5 == null ? null : Number(p.f5.toFixed(4))]),
        symbol: 'none',
        connectNulls: false,
        lineStyle: { width: 2, color: F5_COLOR },
      },
    ],
    legend: {
      top: 4,
      right: 8,
      itemWidth: 14,
      textStyle: { fontSize: 11, color: '#8c8c8c' },
    },
  } as EChartsOption;
}

export { stateLabel };
