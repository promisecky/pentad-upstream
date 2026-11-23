import { Alert, Card, Col, Empty, Grid, Input, Progress, Row, Segmented, Space, Statistic, Table, Tag, Tooltip, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import * as echarts from 'echarts';
import type { ECharts } from 'echarts';
import ReactECharts from 'echarts-for-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { MacroBreadthEtf } from '../api/types';
import { useMacroOverview } from '../hooks/useDailyPick';
import { fmtNum, fmtPct, fmtSignedPct, returnColor } from '../components/common/format';
import {
  buildBreadthOption,
  buildKlineOption,
  buildRegimeOption,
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
  const overview = useMacroOverview();
  const screens = Grid.useBreakpoint();
  const isMobile = !screens.md;
  const [range, setRange] = useState<Range>(() =>
    typeof window !== 'undefined' && window.matchMedia('(max-width: 768px)').matches ? '3y' : 'all',
  );
  const [water, setWater] = useState<Water>('above');
  const [keyword, setKeyword] = useState('');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);

  const data = overview.data;
  const start = range === 'all' ? undefined : yearsAgo(RANGE_YEARS[range]);
  const history = useMemo(
    () => (data?.history ?? []).filter((row) => !start || row.date >= start),
    [data?.history, start],
  );
  const klineOption = useMemo(() => buildKlineOption(history), [history]);
  const breadthOption = useMemo(() => buildBreadthOption(history), [history]);
  const regimeOption = useMemo(() => buildRegimeOption(history, isMobile), [history, isMobile]);
  const latestRow = data?.history?.length ? data.history[data.history.length - 1] : null;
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
  const mobileColumnKeys = ['code', 'name', 'deviation', 'ret5', 'water', 'ma60', 'ret20'];
  const columns = isMobile
    ? (mobileColumnKeys
        .map((key) => allColumns.find((column) => column.key === key))
        .filter(Boolean) as ColumnsType<MacroBreadthEtf>)
    : allColumns;

  if (overview.isLoading) return <Card loading size="small" />;
  if (overview.error) {
    return <Alert type="error" showIcon message="宏观总览加载失败" description={String(overview.error)} />;
  }
  if (!data) {
    return <Alert type="warning" showIcon message="暂无宏观数据" description="请先在数据任务页完成一键准备或宏观回填。" />;
  }

  const macro = data.macro;
  const breadth = data.breadth;
  const gap = macro.hs300_close != null && macro.hs300_ma250 ? macro.hs300_close / macro.hs300_ma250 - 1 : null;
  const risk = Boolean(macro.risk_condition);

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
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
              valueStyle={{ fontSize: 22, color: risk ? '#cf1322' : undefined }}
            />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              阈值 {fmtPct(breadth.threshold, 0)} · 水上 {breadth.above} · 水下 {breadth.below}
            </Typography.Text>
          </Col>
          <Col xs={12} md={6}>
            <Statistic
              title="5日上涨占比 / 20日"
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
          <Col xs={12} md={6}>
            <Statistic title="当前状态" value={risk ? '防御条件成立' : '正常'} valueStyle={{ fontSize: 22 }} />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              breadth60 &lt; 30% 且沪深300 &lt; MA250
            </Typography.Text>
          </Col>
        </Row>
        <Progress
          percent={Math.max(0, Math.min(100, (breadth.value ?? 0) * 100))}
          showInfo={false}
          strokeColor={risk ? '#cf1322' : '#13c2c2'}
          trailColor="#f0f0f0"
          style={{ marginTop: 12 }}
        />
      </Card>

      <Card
        size="small"
        title="沪深300 · K线 / MA250"
        extra={
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            红涨绿跌 · 背景淡绿=MA250 上方（安全） / 淡红=下方（危险）
          </Typography.Text>
        }
      >
        {history.length > 0 ? (
          <ReactECharts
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
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            收盘价高于自身 MA60 的权益 ETF 占比 · 虚线 30%
          </Typography.Text>
        }
      >
        {history.length > 0 ? (
          <ReactECharts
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
        title="市场状态四象限"
        extra={
          <Space size={8} wrap>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              MA250 偏离（左轴）× breadth60（右轴）
            </Typography.Text>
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
          <ReactECharts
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
          <div style={{ maxHeight: 640, overflowY: 'auto', overscrollBehavior: 'contain', paddingRight: 6 }}>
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
                        const color = waterColor(row);
                        const textColor = strength > 0.55 ? '#fff' : row.above ? '#5c0011' : '#135200';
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
                                5日 {fmtSignedPct(row.ret5)} · 20日 {fmtSignedPct(row.ret20)}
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
          </div>
        ) : (
          <Empty description={`暂无${WATER_LABELS[water]}标的`} />
        )}
        <Typography.Text type="secondary" style={{ fontSize: 12, display: 'block', marginTop: 8 }}>
          红色越深 = 水上偏离越大；绿色越深 = 水下偏离越大。热力图区域可滚动，这里只展示市场水位，不展示持仓或交易决策。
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
          scroll={{ x: isMobile ? 660 : 1120 }}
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
