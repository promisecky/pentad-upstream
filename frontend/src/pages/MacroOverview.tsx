import { Alert, Card, Col, Empty, Grid, Input, Progress, Row, Segmented, Space, Statistic, Table, Tag, Tooltip, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import * as echarts from 'echarts';
import type { ECharts } from 'echarts';
import ThemedECharts from '../components/common/ThemedECharts';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { MacroBreadthEtf } from '../api/types';
import { useMacroIntraday, useMacroOverview } from '../hooks/useDailyPick';
import { useTheme } from '../theme/themeContext';
import { fmtNum, fmtPct, fmtSignedPct, returnColor } from '../components/common/format';
import {
  buildBreadthOption,
  buildIntradayBreadthOption,
  buildKlineOption,
  buildRegimeOption,
  buildUpDownOption,
  macroRegime,
  MACRO_REGIMES,
  MACRO_REGIME_ORDER,
  waterColor,
} from '../components/macro/macroOptions';

type Range = '1y' | '3y' | '10y' | 'all';
type Water = 'above' | 'below' | 'all';

const RANGE_OPTIONS = [
  { label: '近1年', value: '1y' },
  { label: '近3年', value: '3y' },
  { label: '近10年', value: '10y' },
  { label: '全历史', value: 'all' },
];

const RANGE_YEARS: Record<Exclude<Range, 'all'>, number> = { '1y': 1, '3y': 3, '10y': 10 };

const WATER_LABELS: Record<Water, string> = { above: '水上', below: '水下', all: '全部' };

const MACRO_CHART_GROUP = 'macro-overview';

type ChartKey = 'kline' | 'breadth' | 'regime';

function yearsAgo(years: number): string {
  const d = new Date();
  d.setFullYear(d.getFullYear() - years);
  const mm = String(d.getMonth() + 1).padStart(2, '0');
  const dd = String(d.getDate()).padStart(2, '0');
  return `${d.getFullYear()}-${mm}-${dd}`;
}

function themeChipColor(theme: { above: number }): string {
  return theme.above > 0 ? 'red' : 'default';
}

/** 宏观总览：只做关键因子显性化，不展示任何策略持仓/交易决策。 */
export default function MacroOverview() {
  const { mode } = useTheme();
  const dark = mode === 'dark';
  const overview = useMacroOverview();
  const screens = Grid.useBreakpoint();
  const isMobile = !screens.md;
  const intraday = useMacroIntraday();
  const [range, setRange] = useState<Range>(() =>
    typeof window !== 'undefined' && window.matchMedia('(max-width: 768px)').matches ? '3y' : 'all',
  );
  const [water, setWater] = useState<Water>('above');
  const [keyword, setKeyword] = useState('');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [upDownRange, setUpDownRange] = useState<'20' | '60' | '120' | 'all'>('60');

  const data = overview.data;
  const live = intraday.data;
  const provisionalLabel = live?.provisional
    ? `今日估算${live.quote_as_of ? ` ${live.quote_as_of.slice(11, 16)}` : ''}`
    : null;
  const liveOption = useMemo(
    () => buildIntradayBreadthOption(live?.points ?? [], live?.threshold ?? 0.3),
    [live?.points, live?.threshold],
  );
  const start = range === 'all' ? undefined : yearsAgo(RANGE_YEARS[range]);
  const allHistory = useMemo(() => {
    const rows = [...(data?.history ?? [])];
    const provisional = live?.provisional;
    if (provisional) {
      const index = rows.findIndex((row) => row.date === provisional.date);
      if (index >= 0) rows[index] = provisional;
      else rows.push(provisional);
      rows.sort((a, b) => a.date.localeCompare(b.date));
    }
    return rows;
  }, [data?.history, live?.provisional]);
  const history = useMemo(
    () => allHistory.filter((row) => !start || row.date >= start),
    [allHistory, start],
  );
  const klineOption = useMemo(() => buildKlineOption(history), [history]);
  const breadthOption = useMemo(() => buildBreadthOption(history), [history]);
  const upDownHistory = useMemo(
    () => (upDownRange === 'all' ? history : history.slice(-Number(upDownRange))),
    [history, upDownRange],
  );
  const upDownOption = useMemo(() => buildUpDownOption(upDownHistory), [upDownHistory]);
  const regimeOption = useMemo(() => buildRegimeOption(history, isMobile), [history, isMobile]);
  const latestRow = allHistory.length ? allHistory[allHistory.length - 1] : null;
  const currentRegime = macroRegime(latestRow);
  const currentRegimeMeta = currentRegime ? MACRO_REGIMES[currentRegime] : null;
  const chartRefs = useRef<Record<ChartKey, ECharts | null>>({ kline: null, breadth: null, regime: null });
  const lastHoverIndex = useRef<number | null>(null);
  const historyRef = useRef(history);
  useEffect(() => {
    historyRef.current = history;
  }, [history]);

  const syncPointer = useCallback((source: ChartKey, index: number, date: string) => {
    (Object.keys(chartRefs.current) as ChartKey[]).forEach((key) => {
      if (key === source) return;
      chartRefs.current[key]?.dispatchAction({
        type: 'updateAxisPointer',
        currTrigger: 'mousemove',
        seriesIndex: 0,
        dataIndex: index,
        axesInfo: [{ axisDim: 'x', axisIndex: 0, value: date }],
      });
    });
  }, []);

  const clearPointer = useCallback((source: ChartKey) => {
    (Object.keys(chartRefs.current) as ChartKey[]).forEach((key) => {
      if (key === source) return;
      chartRefs.current[key]?.dispatchAction({ type: 'updateAxisPointer', currTrigger: 'leave' });
    });
  }, []);

  const registerChart = useCallback(
    (key: ChartKey) => (chart: ECharts) => {
      chart.group = MACRO_CHART_GROUP;
      echarts.connect(MACRO_CHART_GROUP);
      chartRefs.current[key] = chart;
      const zr = chart.getZr();
      zr.on('mousemove', (event: { offsetX: number; offsetY: number }) => {
        const value = chart.convertFromPixel({ xAxisIndex: 0 }, [event.offsetX, event.offsetY]);
        const index = Math.round(Number(Array.isArray(value) ? value[0] : value));
        const row = historyRef.current[index];
        if (!row || index < 0) return;
        if (lastHoverIndex.current === index) return;
        lastHoverIndex.current = index;
        syncPointer(key, index, row.date);
      });
      zr.on('globalout', () => {
        lastHoverIndex.current = null;
        clearPointer(key);
      });
    },
    [clearPointer, syncPointer],
  );
  const counts = useMemo(() => {
    const above = data?.breadth.above ?? 0;
    const total = data?.breadth.valid ?? 0;
    return { above, below: Math.max(0, total - above), all: total };
  }, [data?.breadth.above, data?.breadth.valid]);
  const waterRows = useMemo(() => {
    const rows = data?.breadth.etfs ?? [];
    const filtered =
      water === 'above' ? rows.filter((row) => row.above) : water === 'below' ? rows.filter((row) => !row.above) : rows;
    // 水上从强到弱；水下从弱到强，先看跌得最深的。
    return [...filtered].sort((a, b) => (water === 'below' ? a.deviation - b.deviation : b.deviation - a.deviation));
  }, [data?.breadth.etfs, water]);
  const waterGroups = useMemo(() => {
    const groups = new Map<string, MacroBreadthEtf[]>();
    for (const row of waterRows) {
      const list = groups.get(row.group) ?? [];
      list.push(row);
      groups.set(row.group, list);
    }
    return Array.from(groups.entries()).sort((a, b) => b[1].length - a[1].length);
  }, [waterRows]);
  const themeByGroup = useMemo(
    () => new Map((data?.breadth.themes ?? []).map((theme) => [theme.theme, theme])),
    [data?.breadth.themes],
  );

  const filteredRows = useMemo(() => {
    const text = keyword.trim().toLowerCase();
    if (!text) return waterRows;
    return waterRows.filter((row) =>
      `${row.code} ${row.name ?? ''} ${row.theme} ${row.group}`.toLowerCase().includes(text),
    );
  }, [waterRows, keyword]);

  const allColumns: ColumnsType<MacroBreadthEtf> = [
    { key: 'code', title: '代码', dataIndex: 'code', width: 80 },
    {
      key: 'name',
      title: '名称',
      dataIndex: 'name',
      width: 150,
      render: (value: string | null) => value ?? '—',
    },
    {
      key: 'theme',
      title: '主题',
      dataIndex: 'theme',
      width: 100,
      render: (value: string) => <Tag>{value}</Tag>,
    },
    {
      key: 'water',
      title: '水位',
      dataIndex: 'above',
      width: 74,
      render: (above: boolean) => <Tag color={above ? 'red' : 'green'}>{above ? '水上' : '水下'}</Tag>,
    },
    {
      key: 'ret1',
      title: '今日',
      dataIndex: 'ret1',
      width: 82,
      align: 'right',
      sorter: (a, b) => (a.ret1 ?? -Infinity) - (b.ret1 ?? -Infinity),
      render: (value: number | null) => <span style={{ color: returnColor(value) }}>{fmtSignedPct(value)}</span>,
    },
    {
      key: 'close',
      title: '收盘',
      dataIndex: 'close',
      width: 82,
      align: 'right',
      render: (value: number) => fmtNum(value, 3),
    },
    {
      key: 'ma60',
      title: 'MA60',
      dataIndex: 'ma60',
      width: 82,
      align: 'right',
      render: (value: number) => fmtNum(value, 3),
    },
    {
      key: 'deviation',
      title: '偏离',
      dataIndex: 'deviation',
      width: 88,
      align: 'right',
      sorter: (a, b) => a.deviation - b.deviation,
      render: (value: number) => <span style={{ color: returnColor(value) }}>{fmtSignedPct(value)}</span>,
    },
    {
      key: 'ret5',
      title: '5日',
      dataIndex: 'ret5',
      width: 82,
      align: 'right',
      sorter: (a, b) => (a.ret5 ?? -Infinity) - (b.ret5 ?? -Infinity),
      render: (value: number | null) => <span style={{ color: returnColor(value) }}>{fmtSignedPct(value)}</span>,
    },
    {
      key: 'ret20',
      title: '20日',
      dataIndex: 'ret20',
      width: 82,
      align: 'right',
      sorter: (a, b) => (a.ret20 ?? -Infinity) - (b.ret20 ?? -Infinity),
      render: (value: number | null) => <span style={{ color: returnColor(value) }}>{fmtSignedPct(value)}</span>,
    },
    {
      key: 'amount',
      title: '5日均额(亿)',
      dataIndex: 'amount_yi',
      width: 100,
      align: 'right',
      responsive: ['md'],
      render: (value: number | null) => fmtNum(value, 2),
    },
    {
      key: 'aum',
      title: '规模(亿)',
      dataIndex: 'aum_yi',
      width: 92,
      align: 'right',
      responsive: ['md'],
      render: (value: number | null) => fmtNum(value, 1),
    },
  ];
  const mobileColumnKeys = ['code', 'name', 'ret1', 'deviation', 'ret5', 'water', 'ma60', 'ret20'];
  const columns = isMobile
    ? (mobileColumnKeys
        .map((key) => allColumns.find((column) => column.key === key))
        .filter(Boolean) as ColumnsType<MacroBreadthEtf>)
    : allColumns;

  const liveCard = (
    <Card
      size="small"
      title={
        <Space size={8} wrap>
          <span>今日市场广度</span>
          <Tag color={live?.live ? "red" : live?.points.length ? "default" : "blue"}>
            {live?.live ? "盘中采样" : live?.points.length ? "非交易时段" : "等待采样"}
          </Tag>
        </Space>
      }
      extra={
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {live?.quote_as_of ? `现价 ${live.quote_as_of}` : "每 60 秒采样"} · 阈值：{live?.as_of ?? "上一收盘"} 前 59 个收盘均值
        </Typography.Text>
      }
    >
      {intraday.isLoading ? (
        <Card loading size="small" />
      ) : intraday.error ? (
        <Alert type="error" showIcon message="今日实时广度加载失败" description={String(intraday.error)} />
      ) : live && live.points.length > 0 ? (
        <>
          <Row gutter={[16, 12]}>
            <Col xs={12} md={6}>
              <Statistic
                title="breadth60（盘中估算）"
                value={live.breadth60 == null ? "—" : fmtPct(live.breadth60, 2)}
                valueStyle={{
                  fontSize: 22,
                  color: live.breadth60 != null && live.breadth60 < live.threshold ? "var(--pentad-up)" : undefined,
                }}
              />
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                水上 {live.above} · 水下 {live.below} · 覆盖 {live.valid}
                {live.missing > 0 ? ` · 缺价 ${live.missing}` : ""}
              </Typography.Text>
            </Col>
            <Col xs={12} md={6}>
              <Statistic title="上涨 / 下跌" value={`${live.up} / ${live.down}`} valueStyle={{ fontSize: 22 }} />
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                平盘 {live.flat} · 中位涨跌{" "}
                <span style={{ color: returnColor(live.median_pct) }}>{fmtSignedPct(live.median_pct)}</span>
              </Typography.Text>
            </Col>
            <Col xs={12} md={6}>
              <Statistic
                title="沪深300（现价）"
                value={live.hs300?.price == null ? "—" : fmtNum(live.hs300?.price ?? null, 2)}
                valueStyle={{ fontSize: 22 }}
              />
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                当日{" "}
                <span style={{ color: returnColor(live.hs300?.pct ?? null) }}>{fmtSignedPct(live.hs300?.pct ?? null)}</span>
              </Typography.Text>
            </Col>
            <Col xs={12} md={6}>
              <Statistic title="采样点数" value={live.points.length} valueStyle={{ fontSize: 22 }} />
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                每 60 秒一个点，仅交易时段
              </Typography.Text>
            </Col>
          </Row>
          <Progress
            percent={Math.max(0, Math.min(100, (live.breadth60 ?? 0) * 100))}
            showInfo={false}
            strokeColor={live.breadth60 != null && live.breadth60 < live.threshold ? "var(--pentad-up)" : "var(--pentad-cyan)"}
            trailColor="var(--pentad-border)"
            style={{ marginTop: 12 }}
          />
          {live.points.length > 1 ? (
            <ThemedECharts option={liveOption} style={{ height: 220, overflow: "hidden" }} notMerge />
          ) : (
            <Empty description={live.is_trading ? "采样点不足，60 秒后自动更新" : "非交易时段暂无今日采样"} />
          )}
          <Typography.Text type="secondary" style={{ fontSize: 12, display: "block", marginTop: 6 }}>
            盘中估算：现价高于前 59 个收盘均值，等价于“若今日按现价收盘”的 breadth60；防御触发还需沪深300 &lt; MA250，最终以收盘事实表为准。
          </Typography.Text>
        </>
      ) : (
        <Alert
          type="info"
          showIcon
          message="非交易时段，等待采样"
          description="今日盘中广度尚无采样点；上方宏观数据仍为上一收盘。交易时段每 60 秒更新，防御触发以收盘事实表为准。"
        />
      )}
    </Card>
  );

  if (overview.isLoading)
    return (
      <Space direction="vertical" size={16} style={{ width: "100%" }}>
        {liveCard}
        <Card loading size="small" />
      </Space>
    );
  if (overview.error) {
    return (
      <Space direction="vertical" size={16} style={{ width: "100%" }}>
        {liveCard}
        <Alert type="error" showIcon message="宏观总览加载失败" description={String(overview.error)} />
      </Space>
    );
  }
  if (!data) {
    return (
      <Space direction="vertical" size={16} style={{ width: "100%" }}>
        {liveCard}
        <Alert type="warning" showIcon message="暂无宏观数据" description="请先在数据任务页完成一键准备或宏观回填。" />
      </Space>
    );
  }

  const macro = data.macro;
  const breadth = data.breadth;
  const gap = macro.hs300_close != null && macro.hs300_ma250 ? macro.hs300_close / macro.hs300_ma250 - 1 : null;
  const risk = Boolean(macro.risk_condition);

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      {liveCard}
      <Card
        size="small"
        title={
          <Space size={8} wrap>
            <span>宏观总览</span>
            <Tag color="blue">{data.as_of}</Tag>
            <Tag color={risk ? 'red' : 'green'}>{risk ? '风险条件成立' : '风险条件不成立'}</Tag>
          </Space>
        }
        extra={
          <Segmented
            size="small"
            value={range}
            options={RANGE_OPTIONS}
            onChange={(value) => {
              setRange(value as Range);
              setPage(1);
            }}
          />
        }
      >
        <Row gutter={[16, 12]}>
          <Col xs={12} md={6}>
            <Statistic
              title="沪深300 / MA250"
              value={macro.hs300_close == null ? '—' : fmtNum(macro.hs300_close, 2)}
              valueStyle={{ fontSize: 22 }}
            />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              MA250 {fmtNum(macro.hs300_ma250, 2)} · 偏离{' '}
              <span style={{ color: returnColor(gap) }}>{fmtSignedPct(gap)}</span>
            </Typography.Text>
          </Col>
          <Col xs={12} md={6}>
            <Statistic
              title="breadth60"
              value={breadth.value == null ? '—' : fmtPct(breadth.value, 2)}
              valueStyle={{ fontSize: 22, color: risk ? 'var(--pentad-up)' : undefined }}
            />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              阈值 {fmtPct(breadth.threshold, 0)} · 水上 {breadth.above} · 水下 {breadth.below}
            </Typography.Text>
          </Col>
          <Col xs={12} md={6}>
            <Statistic
              title="今日上涨 / 下跌"
              value={breadth.ret1_up_ratio == null ? '—' : fmtPct(breadth.ret1_up_ratio, 1)}
              suffix={
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  / {breadth.ret1_down_ratio == null ? '—' : fmtPct(breadth.ret1_down_ratio, 1)}
                </Typography.Text>
              }
              valueStyle={{ fontSize: 22 }}
            />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              平盘 {fmtPct(breadth.ret1_flat_ratio, 1)} · 中位 {fmtSignedPct(breadth.median_ret1)} · 有效{' '}
              {breadth.ret1_valid}
            </Typography.Text>
          </Col>
          <Col xs={12} md={6}>
            <Statistic
              title="5日 / 20日上涨占比"
              value={breadth.ret5_up_ratio == null ? '—' : fmtPct(breadth.ret5_up_ratio, 1)}
              suffix={
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  / {breadth.ret20_up_ratio == null ? '—' : fmtPct(breadth.ret20_up_ratio, 1)}
                </Typography.Text>
              }
              valueStyle={{ fontSize: 22 }}
            />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              中位 5日 {fmtSignedPct(breadth.median_ret5)} · 20日 {fmtSignedPct(breadth.median_ret20)}
            </Typography.Text>
          </Col>
        </Row>
        <Progress
          percent={Math.max(0, Math.min(100, (breadth.value ?? 0) * 100))}
          showInfo={false}
          strokeColor={risk ? 'var(--pentad-up)' : 'var(--pentad-cyan)'}
          trailColor="var(--pentad-border)"
          style={{ marginTop: 12 }}
        />
      </Card>

      <Card
        size="small"
        title="沪深300 · K线 / MA250"
        extra={
          <Space size={8} wrap>
            {provisionalLabel && <Tag color="processing">{provisionalLabel}</Tag>}
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              红涨绿跌 · 背景淡绿=MA250 上方（安全） / 淡红=下方（危险）
            </Typography.Text>
          </Space>
        }
      >
        {history.length > 0 ? (
          <ThemedECharts
            option={klineOption}
            style={{ height: isMobile ? 280 : 360, overflow: 'hidden' }}
            notMerge
            onChartReady={registerChart('kline')}
          />
        ) : (
          <Empty description="该区间暂无沪深300 K线" />
        )}
      </Card>

      <Card
        size="small"
        title="breadth60 · 市场宽度"
        extra={
          <Space size={8} wrap>
            {provisionalLabel && <Tag color="processing">{provisionalLabel}</Tag>}
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              收盘价高于自身 MA60 的权益 ETF 占比 · 虚线 30%
            </Typography.Text>
          </Space>
        }
      >
        {history.length > 0 ? (
          <ThemedECharts
            option={breadthOption}
            style={{ height: isMobile ? 200 : 240, overflow: 'hidden' }}
            notMerge
            onChartReady={registerChart('breadth')}
          />
        ) : (
          <Empty description="该区间暂无 breadth60" />
        )}
      </Card>

      <Card
        size="small"
        title="每日涨跌占比"
        extra={
          <Space size={8} wrap>
            <Segmented
              size="small"
              value={upDownRange}
              options={[
                { label: '近20日', value: '20' },
                { label: '近60日', value: '60' },
                { label: '近120日', value: '120' },
                { label: '全历史', value: 'all' },
              ]}
              onChange={(value) => setUpDownRange(value as '20' | '60' | '120' | 'all')}
            />
            {provisionalLabel && <Tag color="processing">{provisionalLabel}</Tag>}
            <Tag color="red">上涨 {fmtPct(breadth.ret1_up_ratio, 1)}</Tag>
            <Tag color="green">下跌 {fmtPct(breadth.ret1_down_ratio, 1)}</Tag>
          </Space>
        }
      >
        {upDownHistory.length > 0 ? (
          <ThemedECharts
            option={upDownOption}
            style={{ height: isMobile ? 200 : 240, overflow: 'hidden' }}
            notMerge
          />
        ) : (
          <Empty description="该区间暂无每日涨跌占比" />
        )}
        <Typography.Text type="secondary" style={{ fontSize: 12, display: 'block', marginTop: 6 }}>
          口径与 breadth60 一致：仅统计 MA60 有效且当日有前收盘的权益 ETF；平盘计入剩余比例，中位涨跌反映横截面强弱。
        </Typography.Text>
      </Card>

      <Card
        size="small"
        title="市场状态四象限"
        extra={
          <Space size={8} wrap>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              MA250 偏离（左轴）× breadth60（右轴）
            </Typography.Text>
            {provisionalLabel && <Tag color="processing">{provisionalLabel}</Tag>}
            {currentRegimeMeta && <Tag color={currentRegimeMeta.color}>{currentRegimeMeta.label}</Tag>}
          </Space>
        }
      >
        <Space size={[6, 6]} wrap style={{ marginBottom: 8 }}>
          {MACRO_REGIME_ORDER.map((key) => {
            const meta = MACRO_REGIMES[key];
            return (
              <Tooltip key={key} title={meta.description}>
                <Tag color={meta.color} style={{ opacity: currentRegime === key ? 1 : 0.55 }}>
                  {meta.label}
                </Tag>
              </Tooltip>
            );
          })}
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            左轴 0 与右轴 30% 对齐；背景四色由两者高低位置决定，悬停同步准星，拖动滑块三图联动
          </Typography.Text>
        </Space>
        {history.length > 0 ? (
          <ThemedECharts
            option={regimeOption}
            style={{ height: isMobile ? 250 : 290, overflow: 'hidden' }}
            notMerge
            onChartReady={registerChart('regime')}
          />
        ) : (
          <Empty description="该区间暂无四象限数据" />
        )}
        <Typography.Text type="secondary" style={{ fontSize: 12, display: 'block', marginTop: 6 }}>
          四象限只描述市场状态，不构成交易信号；背景颜色由当日收盘数据计算。
        </Typography.Text>
      </Card>

      <Card
        size="small"
        title="MA60 水位热力图"
        extra={
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {WATER_LABELS[water]} {waterRows.length} 只 · 按主题分组
          </Typography.Text>
        }
      >
        <Space size={[8, 8]} wrap style={{ marginBottom: 10 }}>
          <Segmented
            size="small"
            value={water}
            options={[
              { label: `水上 ${counts.above}`, value: 'above' },
              { label: `水下 ${counts.below}`, value: 'below' },
              { label: `全部 ${counts.all}`, value: 'all' },
            ]}
            onChange={(value) => {
              setWater(value as Water);
              setPage(1);
            }}
          />
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            红 = 水上，绿 = 水下；颜色越深，偏离 MA60 越远
          </Typography.Text>
        </Space>
        <Space size={[6, 6]} wrap style={{ marginBottom: 10 }}>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            主题水上只数
          </Typography.Text>
          {breadth.themes.map((theme) => (
            <Tooltip
              key={theme.theme}
              title={`${theme.theme}：水上 ${theme.above}/${theme.valid}（${fmtPct(theme.ratio, 1)}）· 水下 ${
                theme.valid - theme.above
              } · 中位偏离 ${fmtSignedPct(theme.median_deviation)}`}
            >
              <Tag color={themeChipColor(theme)}>
                {theme.theme} {theme.above}/{theme.valid}
              </Tag>
            </Tooltip>
          ))}
        </Space>
        {waterGroups.length > 0 ? (
          <Space direction="vertical" size={10} style={{ width: '100%' }}>
              {waterGroups.map(([group, items]) => {
                const theme = themeByGroup.get(group);
                const belowCount = theme ? theme.valid - theme.above : null;
                return (
                  <div key={group}>
                    <Space size={8} wrap style={{ marginBottom: 4 }}>
                      <Tag color={water === 'below' ? 'green' : water === 'above' ? 'red' : 'blue'}>{group}</Tag>
                      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                        {water === 'below'
                          ? `水下 ${items.length} / ${theme?.valid ?? '—'}${
                              belowCount != null && theme?.valid ? ` · ${fmtPct(belowCount / theme.valid, 1)}` : ''
                            }`
                          : water === 'above'
                            ? `水上 ${items.length} / ${theme?.valid ?? '—'}${
                                theme?.ratio != null ? ` · ${fmtPct(theme.ratio, 1)}` : ''
                              }`
                            : `全部 ${items.length} / ${theme?.valid ?? '—'}`}
                      </Typography.Text>
                    </Space>
                    <div
                      style={{
                        display: 'grid',
                        gridTemplateColumns: 'repeat(auto-fill, minmax(132px, 1fr))',
                        gap: 4,
                      }}
                    >
                      {items.map((row) => {
                        const strength = Math.min(1, Math.abs(row.deviation) / 0.12);
                        const color = waterColor(row, dark);
                        const textColor = dark || strength > 0.55 ? '#fff' : row.above ? '#5c0011' : '#135200';
                        return (
                          <Tooltip
                            key={row.code}
                            title={
                              <span>
                                {row.code} {row.name ?? ''}
                                <br />
                                收盘 {fmtNum(row.close, 3)} · MA60 {fmtNum(row.ma60, 3)} · 偏离{' '}
                                {fmtSignedPct(row.deviation)}
                                <br />
                                今日 {fmtSignedPct(row.ret1)} · 5日 {fmtSignedPct(row.ret5)} · 20日 {fmtSignedPct(row.ret20)}
                              </span>
                            }
                          >
                            <div
                              data-testid="water-cell"
                              data-water={row.above ? 'above' : 'below'}
                              style={{
                                background: color,
                                color: textColor,
                                borderRadius: 4,
                                padding: '5px 7px',
                                minHeight: 50,
                                cursor: 'default',
                              }}
                            >
                              <div style={{ fontSize: 11, fontWeight: 600 }}>{row.code}</div>
                              <div
                                style={{
                                  fontSize: 11,
                                  overflow: 'hidden',
                                  textOverflow: 'ellipsis',
                                  whiteSpace: 'nowrap',
                                }}
                              >
                                {(row.name ?? '').replace(/ETF/g, '')}
                              </div>
                              <div style={{ fontSize: 10, opacity: 0.9 }}>
                                {fmtSignedPct(row.deviation)} · 5日 {fmtSignedPct(row.ret5)}
                              </div>
                            </div>
                          </Tooltip>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
          </Space>
        ) : (
          <Empty description={`暂无${WATER_LABELS[water]}标的`} />
        )}
        <Typography.Text type="secondary" style={{ fontSize: 12, display: 'block', marginTop: 8 }}>
          红色越深 = 水上偏离越大；绿色越深 = 水下偏离越大。热力图按主题平铺展示，这里只展示市场水位，不展示持仓或交易决策。
        </Typography.Text>
      </Card>

      <Card
        size="small"
        title={`MA60 ${WATER_LABELS[water]} ETF（${waterRows.length} 只）`}
        extra={
          <Space size={8} wrap>
            <Input.Search
              allowClear
              size="small"
              value={keyword}
              placeholder="搜索代码/名称/主题"
              style={{ width: 220 }}
              onChange={(event) => {
                setKeyword(event.target.value);
                setPage(1);
              }}
              onSearch={(value) => {
                setKeyword(value);
                setPage(1);
              }}
            />
            {keyword && (
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                已筛选 {filteredRows.length} 只
              </Typography.Text>
            )}
          </Space>
        }
      >
        <Space size={[8, 8]} wrap style={{ marginBottom: 10 }}>
          <Segmented
            size="small"
            value={water}
            options={[
              { label: `水上 ${counts.above}`, value: 'above' },
              { label: `水下 ${counts.below}`, value: 'below' },
              { label: `全部 ${counts.all}`, value: 'all' },
            ]}
            onChange={(value) => {
              setWater(value as Water);
              setPage(1);
            }}
          />
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            点击「偏离 / 5日 / 20日」表头可重新排序
          </Typography.Text>
        </Space>
        {isMobile && (
          <Typography.Text type="secondary" style={{ display: 'block', fontSize: 11, marginBottom: 6 }}>
            表格可左右滑动查看更多列
          </Typography.Text>
        )}
        <Table<MacroBreadthEtf>
          size="small"
          rowKey="code"
          columns={columns}
          dataSource={filteredRows}
          scroll={{ x: isMobile ? 740 : 1202 }}
          locale={{ emptyText: `暂无${WATER_LABELS[water]}标的` }}
          pagination={{
            current: page,
            pageSize,
            showSizeChanger: true,
            pageSizeOptions: ['20', '50', '100'],
            showTotal: (total) => `共 ${total} 只`,
            onChange: (nextPage, nextSize) => {
              setPage(nextPage);
              setPageSize(nextSize);
            },
          }}
        />
      </Card>


    </Space>
  );
}
