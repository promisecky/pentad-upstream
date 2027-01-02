import { useMemo } from 'react';
import { Card, Empty, Space, Spin, Tag, Tooltip, Typography } from 'antd';
import * as echarts from 'echarts';
import type { EChartsOption } from 'echarts';
import ThemedECharts from '@/shared/charts/ThemedECharts';
import { useHpiQuadrant } from '@/features/macro/useMacroDaily';
import type { HpiQuadrantRow } from '@/api/types';

const pct = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(0)}%`);

function legTag(name: string, pos: number | null, herd: number | null) {
  const hot = herd != null && herd > 0.9;
  return (
    <Tooltip title={`${name}：120日位置 ${pct(pos)} · 共识分位 ${pct(herd)}${hot ? '（共振态）' : ''}`}>
      <Tag color={hot ? 'red' : pos != null && pos < 0.2 ? 'blue' : 'default'}>
        {name} 位{pct(pos)} 识{pct(herd)}
      </Tag>
    </Tooltip>
  );
}

export default function HpiQuadrantCard({ minDate }: { minDate?: string }) {
  const q = useHpiQuadrant(4000);
  const rows = useMemo(
    () => (q.data?.rows ?? []).filter((r) => !minDate || r.date >= minDate),
    [q.data, minDate],
  );
  const connect = () => echarts.connect('pentad-macro');
  const last: HpiQuadrantRow | undefined = rows[rows.length - 1];

  const option = useMemo<EChartsOption | null>(() => {
    if (rows.length < 2) return null;
    const s1 = rows.filter((r) => r.s1 === 1);
    const s2 = rows.filter((r) => r.s2 === 1);
    const sp = rows.filter((r) => r.split === 1);
    return {
      animation: false,
      group: 'pentad-macro',
      tooltip: {
        trigger: 'axis',
        formatter: (params: unknown) => {
          const item = (params as Array<{ dataIndex: number }>)[0];
          const r = item ? rows[item.dataIndex] : undefined;
          if (!r) return '';
          const sig = [r.s1 ? 'S1派发共识' : '', r.s2 ? 'S2耗尽共识' : '', r.split ? '共识分裂' : '']
            .filter(Boolean).join(' · ') || '无信号';
          return [
            `<b>${r.date}</b>`,
            `全市场共识(羊群占比)：${pct(r.mkt_hf)}（${r.mkt_n}只）`,
            `指数 位${pct(r.idx_pos)} 识${pct(r.idx_herd)}`,
            `进攻 位${pct(r.off_pos)} 识${pct(r.off_herd)}`,
            `防御 位${pct(r.def_pos)} 识${pct(r.def_herd)}`,
            `<span style="color:${r.s1 || r.s2 ? '#d9564c' : '#8c8c8c'}">${sig}</span>`,
          ].join('<br/>');
        },
      },
      legend: { top: 2, right: 8, textStyle: { fontSize: 11, color: '#8c8c8c' } },
      grid: { left: 48, right: 20, top: 30, bottom: 46 },
      dataZoom: [
        { type: 'inside', xAxisIndex: 0 },
        { type: 'slider', xAxisIndex: 0, bottom: 6, height: 16, showDetail: false },
      ],
      xAxis: { type: 'category', data: rows.map((r) => r.date), axisLabel: { color: '#8c8c8c', hideOverlap: true } },
      yAxis: { max: 1, axisLabel: { formatter: (v: number) => `${v * 100}%`, color: '#8c8c8c' },
        splitLine: { lineStyle: { type: 'dashed', opacity: 0.4 } } },
      series: [
        {
          name: '全市场共识(羊群占比)', type: 'line', symbol: 'none',
          data: rows.map((r) => (r.mkt_hf == null ? null : Number(r.mkt_hf.toFixed(3)))),
          lineStyle: { width: 2, color: '#722ed1' },
          markLine: { silent: true, symbol: 'none', label: { formatter: '高共识线 20%', fontSize: 10 },
            data: [{ yAxis: 0.2, lineStyle: { color: '#d9564c', type: 'dashed', opacity: 0.6 } }] },
        },
        {
          name: '指数共识分位', type: 'line', symbol: 'none',
          data: rows.map((r) => (r.idx_herd == null ? null : Number(r.idx_herd.toFixed(3)))),
          lineStyle: { width: 1, color: '#1677ff', opacity: 0.7 },
        },
        {
          name: 'S1派发', type: 'scatter', symbolSize: 7, itemStyle: { color: '#d9564c' },
          data: s1.map((r) => [r.date, 0.97]),
        },
        {
          name: 'S2耗尽', type: 'scatter', symbolSize: 7, itemStyle: { color: '#52c41a' },
          data: s2.map((r) => [r.date, 0.03]),
        },
        {
          name: '分裂日', type: 'scatter', symbolSize: 5, symbol: 'diamond', itemStyle: { color: '#faad14' },
          data: sp.map((r) => [r.date, 0.5]),
        },
      ],
    } as EChartsOption;
  }, [rows]);

  const signals = useMemo(
    () => rows.filter((r) => r.s1 === 1 || r.s2 === 1 || r.split === 1).slice(-8).reverse(),
    [rows],
  );

  return (
    <Card
      size="small"
      title="机构共识四象限（HPI 记录器 · 只记录不决策）"
      extra={
        last ? (
          <Space size={6} wrap>
            {legTag('指数', last.idx_pos, last.idx_herd)}
            {legTag('进攻', last.off_pos, last.off_herd)}
            {legTag('防御', last.def_pos, last.def_herd)}
            <Tag color={last.s1 ? 'red' : last.s2 ? 'green' : last.split ? 'gold' : 'default'}>
              {last.s1 ? 'S1 派发共识' : last.s2 ? 'S2 耗尽共识' : last.split ? '共识分裂' : '无信号'}
            </Tag>
          </Space>
        ) : null
      }
    >
      <Spin spinning={q.isLoading}>
        {option ? (
          <>
            <ThemedECharts option={option} style={{ height: 260 }} notMerge onChartReady={connect} />
            <Space size={[6, 6]} wrap style={{ marginTop: 8 }}>
              {signals.map((r) => (
                <Tag key={r.date} color={r.s1 ? 'red' : r.s2 ? 'green' : 'gold'}>
                  {r.date} {r.s1 ? 'S1' : r.s2 ? 'S2' : '分裂'}
                </Tag>
              ))}
              {signals.length === 0 && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="近期无信号" />}
            </Space>
            <Typography.Text type="secondary" style={{ fontSize: 12, display: 'block', marginTop: 6 }}>
              共识=日内路径重复度两年分位（机构共振脚印）；位置=120日区间分位。
              S1=进攻腿高位共振（派发端耗尽）· S2=低位共振并集口径（割肉端耗尽，t=+3.01）·
              分裂=指数共振而板块走新路。历史全量已回填，每日 19:10 随 dejavu 任务自动记录。
            </Typography.Text>
          </>
        ) : (
          <Empty description="暂无四象限数据" />
        )}
      </Spin>
    </Card>
  );
}
