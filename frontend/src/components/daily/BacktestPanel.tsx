import { Alert, App as AntdApp, Button, Card, Col, DatePicker, Grid, Row, Segmented, Space, Statistic, Table, Tag, Tooltip, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useQueryClient } from '@tanstack/react-query';
import dayjs from 'dayjs';
import ThemedECharts from '../common/ThemedECharts';
import { useMemo, useState } from 'react';
import type { StrategyCompareSeries } from '../../api/types';
import { useStrategyCompare } from '../../hooks/useDailyPick';
import { clearCompareCache } from '../../lib/compareCache';
import { fmtPct, fmtSignedPct, returnColor } from '../common/format';
import { buildCompareOption, STRATEGY_META } from './compareOption';

type Range = '3y' | '1y' | 'all' | 'since';

const RANGE_OPTIONS = [
  { label: '近1年', value: '1y' },
  { label: '近3年', value: '3y' },
  { label: '全历史', value: 'all' },
  { label: '自选', value: 'since' },
];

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
  const queryClient = useQueryClient();
  const { message } = AntdApp.useApp();
  const screens = Grid.useBreakpoint();
  const isMobile = !screens.md;
  const [range, setRange] = useState<Range>('3y');
  const [since, setSince] = useState<string | null>(null);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [clearing, setClearing] = useState(false);
  const start = range === 'all' ? undefined : range === 'since' ? since ?? undefined : yearsAgo(range === '1y' ? 1 : 3);
  const compare = useStrategyCompare(start);
  const loaded = compare.data;
  const data = loaded?.data;

  const option = useMemo(() => (data ? buildCompareOption(data, isMobile) : null), [data, isMobile]);
  const benchmarkCum = data?.benchmark.stats.cumulative ?? null;

  async function handleClearCache() {
    setClearing(true);
    try {
      const cleared = await clearCompareCache();
      await queryClient.invalidateQueries({ queryKey: ['strategy', 'compare'] });
      if (cleared) message.success('已清除策略对比缓存');
      else message.warning('当前浏览器不支持 IndexedDB 缓存');
    } finally {
      setClearing(false);
    }
  }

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
            {loaded && (
              <Tooltip
                title={`IndexedDB 缓存于 ${new Date(loaded.savedAt).toLocaleString()}；数据 revision 未变时不会重拉对比数据`}
              >
                <Tag color={loaded.cache === 'hit' ? 'green' : loaded.cache === 'refreshed' ? 'blue' : 'default'}>
                  {loaded.cache === 'hit' ? '缓存命中' : loaded.cache === 'refreshed' ? '已更新缓存' : '首次加载'}
                </Tag>
              </Tooltip>
            )}
            <Button size="small" onClick={handleClearCache} loading={clearing}>
              清除缓存
            </Button>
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
                  背景：绿=都正常，橙=仅MA250下方，蓝=仅breadth60&lt;30%，红=两者都差；竖线：橙=防御触发，蓝=恢复，红=年线空仓
                </Typography.Text>
              }
            >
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
                    etf_daily 收盘价重算，防御历史为迁移快照，二者可能有日级差异。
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
              防御历史为迁移快照，最新持仓以“今日”页为准。
            </Typography.Text>
          </Space>
        )}
      </Card>
    </Space>
  );
}
