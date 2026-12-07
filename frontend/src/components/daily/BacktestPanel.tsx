import { Alert, Button, Card, Col, DatePicker, Grid, Popover, Row, Segmented, Select, Space, Statistic, Table, Tag, Tooltip, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { DeleteOutlined, SaveOutlined, SettingOutlined } from '@ant-design/icons';
import dayjs from 'dayjs';
import ThemedECharts from '../common/ThemedECharts';
import { useEffect, useMemo, useState } from 'react';
import type { StrategyCompareSeries } from '../../api/types';
import { useStrategyCompare } from '../../hooks/useDailyPick';
import { fmtPct, fmtSignedPct, returnColor } from '../common/format';
import { MACRO_REGIMES, MACRO_REGIME_ORDER } from '../macro/macroOptions';
import { buildCompareOption, STRATEGY_META } from './compareOption';

type Range = '3y' | '1y' | 'all' | 'since';

const RANGE_OPTIONS = [
  { label: '近1年', value: '1y' },
  { label: '近3年', value: '3y' },
  { label: '全历史', value: 'all' },
  { label: '自选', value: 'since' },
];

const SAVED_STARTS_KEY = 'pentad.compare.savedStarts';
const RANGE_KEY = 'pentad.compare.range';
const SINCE_KEY = 'pentad.compare.since';
const EVAL_START = '2018-01-01';
const RANGE_VALUES: Range[] = ['1y', '3y', 'all', 'since'];
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

function readStorage(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeStorage(key: string, value: string | null): void {
  try {
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
  } catch {
    // localStorage can be unavailable in private mode / embedded browsers.
  }
}

function validStart(value: string): boolean {
  if (!DATE_RE.test(value)) return false;
  const date = dayjs(value);
  return (
    date.isValid() &&
    !date.isAfter(dayjs(), 'day') &&
    !date.isBefore(dayjs('2015-01-05'), 'day')
  );
}

function readSavedStarts(): string[] {
  const raw = readStorage(SAVED_STARTS_KEY);
  if (!raw) return [];
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter((value): value is string => typeof value === 'string' && validStart(value));
  } catch {
    return [];
  }
}

function readInitialSince(): string | null {
  const stored = readStorage(SINCE_KEY);
  return stored && validStart(stored) ? stored : null;
}

function readInitialRange(): Range {
  const stored = readStorage(RANGE_KEY) as Range | null;
  if (!stored || !RANGE_VALUES.includes(stored)) return '3y';
  if (stored === 'since' && !readInitialSince()) return '3y';
  return stored;
}

function yearsAgo(years: number): string {
  const d = new Date();
  d.setFullYear(d.getFullYear() - years);
  const mm = String(d.getMonth() + 1).padStart(2, '0');
  const dd = String(d.getDate()).padStart(2, '0');
  return `${d.getFullYear()}-${mm}-${dd}`;
}

function stateTag(state: StrategyCompareSeries['state']) {
  if (!state) return <Tag>—</Tag>;
  if (state.state === 'cash') return <Tag color="red">空仓</Tag>;
  if (state.state === 'defense') return <Tag color="orange">防御中</Tag>;
  return <Tag color="green">正常</Tag>;
}

function latestEvent(strategy: StrategyCompareSeries): string {
  const event = strategy.events[strategy.events.length - 1];
  if (!event) return '—';
  const label: Record<string, string> = {
    defense_trigger: '防御触发',
    defense_recover: '防御恢复',
    gate_cash: '年线空仓',
    gate_reopen: '年线恢复',
  };
  return `${event.event_date} ${label[event.event_type] ?? event.event_type}`;
}

/** 策略对比：三策略 + 沪深300 同图，三张摘要卡，不再混入 legacy 归因/研究指标。 */
export default function BacktestPanel() {
  const screens = Grid.useBreakpoint();
  const isMobile = !screens.md;
  const [range, setRange] = useState<Range>(readInitialRange);
  const [since, setSince] = useState<string | null>(readInitialSince);
  const [savedStarts, setSavedStarts] = useState<string[]>(readSavedStarts);
  const [pickerOpen, setPickerOpen] = useState(false);
  const start =
    range === 'all' ? undefined : range === 'since' ? since ?? EVAL_START : yearsAgo(range === '1y' ? 1 : 3);
  const compare = useStrategyCompare(start);
  const data = compare.data;

  useEffect(() => writeStorage(RANGE_KEY, range), [range]);
  useEffect(() => writeStorage(SINCE_KEY, since), [since]);
  useEffect(() => writeStorage(SAVED_STARTS_KEY, JSON.stringify(savedStarts)), [savedStarts]);

  const savedOptions = useMemo(
    () =>
      Array.from(new Set([EVAL_START, ...savedStarts]))
        .filter((date) => date !== EVAL_START)
        .sort((a, b) => b.localeCompare(a)),
    [savedStarts],
  );
  const startOptions = useMemo(
    () => [
      { value: EVAL_START, label: EVAL_START },
      ...savedOptions.map((date) => ({ value: date, label: date })),
    ],
    [savedOptions],
  );
  const savedSince = since ? savedStarts.includes(since) : false;
  const selectableSince =
    since && (since === EVAL_START || savedStarts.includes(since)) ? since : undefined;
  const saveSince = () => {
    if (!since || savedStarts.includes(since)) return;
    setSavedStarts((prev) => [since, ...prev]);
  };
  const removeSince = (date: string) => {
    setSavedStarts((prev) => prev.filter((value) => value !== date));
  };

  const option = useMemo(() => (data ? buildCompareOption(data, isMobile) : null), [data, isMobile]);
  const benchmarkCum = data?.benchmark.stats.cumulative ?? null;

  const columns: ColumnsType<StrategyCompareSeries> = [
    {
      title: '策略',
      width: 120,
      render: (_, row) => <Tag color={STRATEGY_META[row.strategy_id].color}>{STRATEGY_META[row.strategy_id].label}</Tag>,
    },
    {
      title: '区间累计',
      width: 108,
      align: 'right',
      render: (_, row) => <span style={{ color: returnColor(row.stats.cumulative) }}>{fmtSignedPct(row.stats.cumulative)}</span>,
    },
    {
      title: '最大回撤',
      width: 108,
      align: 'right',
      render: (_, row) => <span style={{ color: returnColor(row.stats.max_drawdown) }}>{fmtSignedPct(row.stats.max_drawdown)}</span>,
    },
    {
      title: '相对沪深300',
      width: 116,
      align: 'right',
      render: (_, row) => {
        const excess = row.stats.cumulative != null && benchmarkCum != null ? row.stats.cumulative - benchmarkCum : null;
        return <span style={{ color: returnColor(excess) }}>{fmtSignedPct(excess)}</span>;
      },
    },
    { title: '当前状态', width: 100, render: (_, row) => stateTag(row.state) },
    { title: '最近事件', render: (_, row) => <Typography.Text style={{ fontSize: 12 }}>{latestEvent(row)}</Typography.Text> },
  ];

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card
        size="small"
        title="三策略对比"
        extra={
          <Space size={8} wrap>
            <Segmented
              size="small"
              value={range}
              options={RANGE_OPTIONS}
              onChange={(value) => {
                const next = value as Range;
                setRange(next);
                if (next === 'since') setPickerOpen(true);
              }}
            />
            <Select
              size="small"
              placeholder="自选起点"
              style={{ width: 180 }}
              value={range === 'since' ? selectableSince : undefined}
              options={startOptions}
              onChange={(value) => {
                setSince(value);
                setRange('since');
              }}
            />
            <DatePicker
              size="small"
              allowClear
              placeholder="选起点"
              style={{ width: 124 }}
              value={since ? dayjs(since) : null}
              open={pickerOpen}
              onOpenChange={setPickerOpen}
              disabledDate={(d) => d.isAfter(dayjs(), 'day') || d.isBefore(dayjs('2015-01-05'), 'day')}
              onChange={(d) => {
                setSince(d ? d.format('YYYY-MM-DD') : null);
                setRange(d ? 'since' : '3y');
              }}
            />
            <Tooltip title={!since ? '先选一个起点' : savedSince ? '已保存' : '保存当前起点'}>
              <Button
                size="small"
                type="text"
                aria-label="保存当前起点"
                icon={<SaveOutlined />}
                onClick={saveSince}
                disabled={!since || savedSince}
              >
                保存
              </Button>
            </Tooltip>
            {savedStarts.length > 0 && (
              <Popover
                trigger="click"
                placement="bottomRight"
                content={
                  <div style={{ minWidth: 200 }}>
                    <Typography.Text strong style={{ display: 'block', marginBottom: 8 }}>
                      已保存起点
                    </Typography.Text>
                    {savedStarts.map((date) => (
                      <div
                        key={date}
                        style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}
                      >
                        <Typography.Text>{date}</Typography.Text>
                        <Button
                          type="text"
                          size="small"
                          danger
                          aria-label={`删除 ${date}`}
                          icon={<DeleteOutlined />}
                          onClick={() => removeSince(date)}
                        />
                      </div>
                    ))}
                  </div>
                }
              >
                <Button
                  size="small"
                  type="text"
                  aria-label="管理已保存起点"
                  title="管理已保存起点"
                  icon={<SettingOutlined />}
                />
              </Popover>
            )}
          </Space>
        }
      >
        {compare.isLoading && <Card size="small" loading />}
        {compare.error && <Alert type="error" showIcon message="策略对比加载失败" description={String(compare.error)} />}
        {data && (
          <Space direction="vertical" size={12} style={{ width: '100%' }}>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              区间截止 {data.as_of ?? '—'} · 日收盘复利、区间首日归零、不扣费用；2015-2017 仅作探索，不作正式结论。
            </Typography.Text>
            <Row gutter={[16, 12]}>
              {data.strategies.map((strategy) => (
                <Col xs={24} md={8} key={strategy.strategy_id}>
                  <Card size="small" title={<Space><Tag color={STRATEGY_META[strategy.strategy_id].color}>{STRATEGY_META[strategy.strategy_id].label}</Tag>{stateTag(strategy.state)}</Space>}>
                    <Row gutter={8}>
                      <Col span={12}>
                        <Statistic
                          title="区间累计"
                          value={fmtSignedPct(strategy.stats.cumulative)}
                          valueStyle={{ color: returnColor(strategy.stats.cumulative), fontSize: 20 }}
                        />
                      </Col>
                      <Col span={12}>
                        <Statistic
                          title="最大回撤"
                          value={fmtSignedPct(strategy.stats.max_drawdown)}
                          valueStyle={{ color: returnColor(strategy.stats.max_drawdown), fontSize: 20 }}
                        />
                      </Col>
                    </Row>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      {strategy.stats.days} 个交易日 · 最近事件 {latestEvent(strategy)}
                    </Typography.Text>
                  </Card>
                </Col>
              ))}
            </Row>
            <Card
              size="small"
              title="宏观 / 累计净值 / 回撤"
              extra={
                <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                  竖线：橙=防御触发，蓝=恢复，红=年线空仓
                </Typography.Text>
              }
            >
              <Space size={[6, 6]} wrap style={{ marginBottom: 8 }}>
                {MACRO_REGIME_ORDER.map((key) => {
                  const meta = MACRO_REGIMES[key];
                  return (
                    <Tooltip key={key} title={meta.description}>
                      <Tag color={meta.color} style={{ marginInlineEnd: 0 }}>
                        {meta.label}
                      </Tag>
                    </Tooltip>
                  );
                })}
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  背景色：按沪深300/MA250 与 breadth60 的相对位置着色
                </Typography.Text>
              </Space>
              {option ? (
                <>
                  <ThemedECharts
                    key={isMobile ? 'compare-mobile' : 'compare-desktop'}
                    option={option}
                    style={{ height: isMobile ? 560 : 720 }}
                    notMerge
                  />
                  <Typography.Text type="secondary" style={{ fontSize: 11, display: 'block', marginTop: 4 }}>
                    上格：沪深300/MA250 偏离（左轴）与 breadth60（右轴，虚线 30%）；中格：三策略累计；下格：回撤。
                    悬停图表查看当天三策略的状态、持仓 ETF、单票涨跌、组合涨跌与防御条件；组合今日按策略净值，持仓加权按
                    etf_daily 收盘价重算，防御篮子按触发日及以前的数据点时计算。
                  </Typography.Text>
                </>
              ) : (
                <Typography.Text type="secondary">该区间暂无净值数据</Typography.Text>
              )}
            </Card>
            <Table<StrategyCompareSeries>
              size="small"
              rowKey="strategy_id"
              columns={columns}
              dataSource={data.strategies}
              pagination={false}
              scroll={{ x: 860 }}
            />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              沪深300 区间累计 {fmtPct(benchmarkCum, 2)}；策略累计与回撤均来自同一 `strategy_nav` 读模型，
              防御持仓与净值由点时决策链计算，最新持仓以“今日”页为准。
            </Typography.Text>
          </Space>
        )}
      </Card>
    </Space>
  );
}
