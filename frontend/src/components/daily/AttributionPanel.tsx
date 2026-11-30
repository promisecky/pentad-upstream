import { Card, Col, DatePicker, Row, Segmented, Space, Statistic, Tag, Typography } from 'antd';
import dayjs from 'dayjs';
import ThemedECharts from '../common/ThemedECharts';
import { useMemo, useState } from 'react';
import type { DailyAttribution } from '../../api/types';
import { buildDailyBarsOption } from './attributionOption';
import { DefenseStrip } from './DefensePanel';
import { useDefenseHistory, useStrategyEvents, useStrategyNav, useStrategyNodes } from '../../hooks/useDailyPick';
import { buildDailyWindow } from './window';
import {
  buildWeeklyNavOption,
  summarizeWeeklyNav,
  type DefenseCurvePoint,
  type GateMode,
  type Sampling,
} from './weeklyNavOption';
import type { StrategyNodePoint } from './weeklyNavOption';
import { fmtSignedPct, returnColor } from '../common/format';

interface Props {
  data: DailyAttribution | undefined;
  strategy?: 'core' | 'gated' | 'defense';
}

type Range = 'all' | 'ytd' | 'since';
type View = 'cumulative' | 'daily';

const RANGE_OPTIONS = [
  { label: '全历史', value: 'all' },
  { label: '今年以来', value: 'ytd' },
  { label: '自选起点', value: 'since' },
];

const VIEW_OPTIONS = [
  { label: '累计净值', value: 'cumulative' },
  { label: '每日涨跌', value: 'daily' },
];

const SAMPLING_OPTIONS = [
  { label: '日净值', value: 'daily' },
  { label: '仅调仓日', value: 'node' },
];

const GATE_OPTIONS = [
  { label: '关闭', value: 'off' },
  { label: '开启', value: 'on' },
  { label: '对照', value: 'compare' },
];

const VIEW_KEYS: View[] = ['cumulative', 'daily'];

function initialView(): View {
  const value = new URLSearchParams(window.location.search).get('view') as View | null;
  return value && VIEW_KEYS.includes(value) ? value : 'cumulative';
}

function initialSampling(): Sampling {
  return new URLSearchParams(window.location.search).get('sampling') === 'node' ? 'node' : 'daily';
}

function initialRange(): Range {
  const value = new URLSearchParams(window.location.search).get('range');
  return value === 'all' || value === 'since' ? value : 'ytd';
}

function initialGate(): GateMode {
  const value = new URLSearchParams(window.location.search).get('gate');
  // 历史页默认同时展示年线开启/关闭与策略+防御三条线；?gate=off 可回到单线。
  return value === 'on' || value === 'off' || value === 'compare' ? value : 'compare';
}

const VIEW_LABELS: Record<View, string> = {
  cumulative: '周度调仓·累计净值',
  daily: '周度调仓·每日涨跌',
};

function stitchDefenseCurve(
  points: { signal_date: string; core: number | null }[],
  riskPoints: { date: string; risk: boolean; active?: boolean }[],
  defensePoints: { date: string; nav: number }[],
): { date: string; nav: number }[] {
  if (points.length === 0 || defensePoints.length === 0) return [];
  const risk = new Map(riskPoints.map((p) => [p.date, p.active ?? p.risk]));
  const defNav = new Map(defensePoints.map((p) => [p.date.slice(0, 10), p.nav]));
  const out: { date: string; nav: number }[] = [];
  let nav = 1;
  for (let i = 0; i < points.length; i += 1) {
    const point = points[i];
    if (i > 0 && point.core != null && points[i - 1].core != null) {
      const coreRet = (1 + point.core) / (1 + (points[i - 1].core as number)) - 1;
      const prevDate = points[i - 1].signal_date;
      const isRisk = risk.get(point.signal_date) === true;
      const cur = defNav.get(point.signal_date);
      const prev = defNav.get(prevDate);
      const ret = isRisk && cur != null && prev != null && prev !== 0 ? cur / prev - 1 : coreRet;
      nav *= 1 + ret;
    }
    out.push({ date: point.signal_date, nav });
  }
  return out;
}

function summarizeStitched(
  points: { signal_date: string; node?: boolean }[],
  curve: { date: string; nav: number }[],
  sampling: Sampling,
): { cumulative: number | null; maxDrawdown: number | null } {
  const nav = new Map(curve.map((p) => [p.date, p.nav]));
  const values = points
    .filter((p) => sampling === 'daily' || p.node)
    .map((p) => nav.get(p.signal_date))
    .filter((v): v is number => v != null);
  if (values.length === 0) return { cumulative: null, maxDrawdown: null };
  let peak = values[0];
  let worst = 0;
  for (const v of values) {
    peak = Math.max(peak, v);
    worst = Math.min(worst, v / peak - 1);
  }
  return { cumulative: values[values.length - 1] - 1, maxDrawdown: worst };
}

function statColor(value: number | null | undefined): string | undefined {
  return value == null ? undefined : returnColor(value);
}

export default function AttributionPanel({ data, strategy = 'core' }: Props) {
  const [range, setRange] = useState<Range>(initialRange);
  const [since, setSince] = useState<string | null>(null);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [view, setView] = useState<View>(initialView);
  const [sampling, setSampling] = useState<Sampling>(initialSampling);
  const [gate, setGate] = useState<GateMode>(initialGate);
  const defenseHistory = useDefenseHistory();
  const defenseNav = useStrategyNav('defense');
  const defenseEvents = useStrategyEvents('defense');
  const coreNodes = useStrategyNodes('core');
  const gatedNodes = useStrategyNodes('gated');
  const defenseNodes = useStrategyNodes('defense');
  const defensePoints = useMemo(() => defenseHistory.data?.points ?? [], [defenseHistory.data]);
  const cumulative = useMemo(() => data?.cumulative ?? [], [data]);
  const year = useMemo(() => {
    const last = cumulative[cumulative.length - 1];
    return last ? Number(last.signal_date.slice(0, 4)) : undefined;
  }, [cumulative]);
  const settledLast = useMemo(() => {
    for (let i = cumulative.length - 1; i >= 0; i -= 1) {
      if (cumulative[i].core != null) return cumulative[i].signal_date;
    }
    return undefined;
  }, [cumulative]);
  const ytdYear = !since && range === 'ytd' ? year : undefined;
  const window = useMemo(() => buildDailyWindow(cumulative, { year: ytdYear, since }), [cumulative, ytdYear, since]);
  // 日频柱状图按日展示, 采样开关只影响累计净值图。
  const effectiveSampling: Sampling = view === 'daily' ? 'daily' : sampling;
  const defenseCurve = useMemo<DefenseCurvePoint[]>(
    () => (defenseNav.data?.points ?? []).map((p) => ({ date: p.date, nav: p.nav })),
    [defenseNav.data],
  );
  const strategyNodes = useMemo<StrategyNodePoint[]>(() => {
    const gated = new Map((gatedNodes.data?.nodes ?? []).map((n) => [n.signal_date, n]));
    const defense = new Map((defenseNodes.data?.nodes ?? []).map((n) => [n.signal_date, n]));
    return (coreNodes.data?.nodes ?? []).map((core) => {
      const g = gated.get(core.signal_date);
      const d = defense.get(core.signal_date);
      const toPoint = (holdings: typeof core.holdings) =>
        holdings.map((h) => ({
          code: h.code,
          name: h.name,
          entry_date: h.entry_date ?? '',
          weight: h.weight,
        }));
      return {
        date: core.signal_date,
        gate: g?.state?.state !== 'cash',
        risk: d?.state?.state === 'defense',
        defense_active: d?.state?.state === 'defense',
        core: toPoint(core.holdings),
        gated: toPoint(g?.holdings ?? []),
        defense: toPoint(d?.holdings ?? []),
      };
    });
  }, [coreNodes.data, gatedNodes.data, defenseNodes.data]);
  const stitchedDefense = useMemo(
    () => stitchDefenseCurve(window.points, defensePoints, defenseCurve),
    [window.points, defensePoints, defenseCurve],
  );
  const defenseSummary = useMemo(
    () => summarizeStitched(window.points, stitchedDefense, view === 'daily' ? 'daily' : effectiveSampling),
    [window.points, stitchedDefense, view, effectiveSampling],
  );

  const weekly = useMemo(
    () => summarizeWeeklyNav(window, effectiveSampling, gate),
    [window, effectiveSampling, gate],
  );
  // 所选日期可能落在非交易日, 展示吸附后的信号日, 保证标题与曲线起点一致。
  const startDate = since ? (window.points[0]?.signal_date ?? since) : null;
  const option = useMemo(() => {
    if (view === 'daily') return buildDailyBarsOption(window, gate);
    return buildWeeklyNavOption(window, effectiveSampling, gate, defensePoints, stitchedDefense, strategyNodes, (defenseEvents.data?.events ?? []).map((e) => ({ date: e.event_date, event_type: e.event_type })), strategy);
  }, [window, view, gate, effectiveSampling, defensePoints, stitchedDefense, strategyNodes, defenseEvents.data, strategy]);

  if (!data || data.days.length === 0) {
    return <Card size="small" title="频率对照归因">暂无带事后收益的日度记录</Card>;
  }

  const rangeLabel = startDate ? `自 ${startDate} 起` : range === 'ytd' ? `${year ?? '-'} 年以来` : '全历史';
  const title = `频率对照归因（${rangeLabel}，${VIEW_LABELS[view]}）`;
  const stats = [
    { title: '评估天数', value: weekly.days, color: undefined },
    { title: '调仓节点', value: weekly.nodes, color: undefined },
    { title: '年线关闭累计', value: fmtSignedPct(weekly.off.cumulative), color: statColor(weekly.off.cumulative) },
    { title: '年线关闭回撤', value: fmtSignedPct(weekly.off.maxDrawdown), color: statColor(weekly.off.maxDrawdown) },
    { title: '年线开启累计', value: fmtSignedPct(weekly.on.cumulative), color: statColor(weekly.on.cumulative) },
    { title: '年线开启回撤', value: fmtSignedPct(weekly.on.maxDrawdown), color: statColor(weekly.on.maxDrawdown) },
    { title: '策略+防御累计', value: fmtSignedPct(defenseSummary.cumulative), color: statColor(defenseSummary.cumulative) },
    { title: '策略+防御回撤', value: fmtSignedPct(defenseSummary.maxDrawdown), color: statColor(defenseSummary.maxDrawdown) },
  ];
  const anchorNote = startDate
    ? `，以 ${startDate} 为起点归零`
    : range === 'ytd'
      ? '，年初起点归零（含收益落在本年的跨年结算日）'
      : '';
  const note =
    view === 'daily'
      ? `柱体为策略持仓的日收益，红涨绿跌；年线关闭/开启可单看，也可对照。年线开启 = 信号日沪深300 收盘 > MA250（严格大于，未热身按空仓）才承受当日收益，否则空仓记 0；淡红色背景 = MA250 下方。不扣手续费。${startDate ? ` 仅显示 ${startDate} 起。` : ''}`
      : `周度调仓：5 日节点换仓。日净值每天 mark-to-market；仅调仓日只在换仓节点取点，中间不画波动。年线开关独立叠加：关闭 = 不看年线；开启 = 沪深300 收盘 > MA250 才执行；对照 = 两条都画；淡红色背景 = 沪深300 收盘低于 MA250（策略空仓）；淡蓝色背景 = 动态防御状态（breadth60 < 30% 且沪深300 < MA250）；橙色线 = 策略 + 动态防御（40% 权益 / 60% 国债，研究回测，样本自 2015 起，2015-2017 ETF 较少仅作探索，数据截至 ${defenseCurve[defenseCurve.length - 1]?.date.slice(0, 10) ?? '—'}）。仅调仓日时 x 轴只标注换仓节点，不展示非调仓日日期。上格为累计净值，下格为回撤；tooltip 显示当日延续的持仓及各自买入节点。按日频收益复利${anchorNote}，不扣手续费与申赎摩擦。`;

  return (
    <Card
      size="small"
      title={title}
      extra={
        <Space size={8} wrap>
          <Space size={4}>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              自
            </Typography.Text>
            <DatePicker
              size="small"
              allowClear
              placeholder="选一日"
              style={{ width: 124 }}
              value={startDate ? dayjs(startDate) : null}
              open={pickerOpen}
              onOpenChange={setPickerOpen}
              disabledDate={(d) => {
                const day = d.format('YYYY-MM-DD');
                const first = cumulative[0]?.signal_date;
                return (first != null && day < first) || (settledLast != null && day > settledLast);
              }}
              onChange={(d) => {
                setSince(d ? d.format('YYYY-MM-DD') : null);
                setRange(d ? 'since' : 'all');
              }}
            />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              起
            </Typography.Text>
          </Space>
          <Segmented
            size="small"
            options={RANGE_OPTIONS}
            value={range}
            onChange={(v) => {
              const next = v as Range;
              setRange(next);
              if (next === 'since') {
                setPickerOpen(true);
                return;
              }
              setSince(null);
              setPickerOpen(false);
            }}
          />
          <Segmented size="small" options={VIEW_OPTIONS} value={view} onChange={(v) => setView(v as View)} />
        </Space>
      }
    >
      <DefenseStrip />
      <Space size={16} wrap style={{ marginBottom: 12 }}>
        <Tag color="blue">周度调仓</Tag>
        <Space size={4}>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            净值采样
          </Typography.Text>
          <Segmented
            size="small"
            options={SAMPLING_OPTIONS}
            value={effectiveSampling}
            disabled={view === 'daily'}
            onChange={(v) => setSampling(v as Sampling)}
          />
        </Space>
        <Space size={4}>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            年线开关
          </Typography.Text>
          <Segmented size="small" options={GATE_OPTIONS} value={gate} onChange={(v) => setGate(v as GateMode)} />
        </Space>
      </Space>
      <Row gutter={16}>
        {stats.map((s) => (
          <Col xs={12} sm={8} md={3} key={s.title}>
            <Statistic title={s.title} value={s.value} valueStyle={{ color: s.color, fontSize: 20 }} />
          </Col>
        ))}
      </Row>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        {note}
      </Typography.Text>
      {window.points.length === 0 ? (
        <Typography.Paragraph type="secondary" style={{ marginTop: 24 }}>
          该区间还没有已结算的日度记录
        </Typography.Paragraph>
      ) : (
        <ThemedECharts option={option} style={{ height: view === 'cumulative' ? 580 : 360 }} notMerge />
      )}
    </Card>
  );
}
