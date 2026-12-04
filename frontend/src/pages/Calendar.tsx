import { LeftOutlined, ReloadOutlined, RightOutlined } from '@ant-design/icons';
import {
  Alert,
  Button,
  Calendar,
  Card,
  Collapse,
  Col,
  Empty,
  Grid,
  List,
  Row,
  Segmented,
  Space,
  Tag,
  Tooltip,
  Typography,
} from 'antd';
import type { CalendarProps } from 'antd';
import dayjs, { type Dayjs } from 'dayjs';
import { useEffect, useMemo, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import type { CalendarCategory, CalendarEvent, CalendarLayer, CalendarStatus } from '../api/types';
import { useCalendar, useCalendarRefreshStatus, useStartCalendarRefresh } from '../hooks/useCalendar';

type Filter = 'macro' | 'all' | 'data' | 'policy' | 'system';

const FILTERS: { label: string; value: Filter }[] = [
  { label: '宏观', value: 'macro' },
  { label: '数据', value: 'data' },
  { label: '政策', value: 'policy' },
  { label: '系统', value: 'system' },
  { label: '全部', value: 'all' },
];

const CATEGORY_META: Record<CalendarCategory, { label: string; color: string }> = {
  data: { label: '数据', color: 'blue' },
  policy: { label: '政策', color: 'gold' },
  system: { label: '系统', color: 'default' },
};

const LAYER_META: Record<CalendarLayer, { label: string; color: string }> = {
  liquidity: { label: '流动性', color: 'blue' },
  growth: { label: '增长', color: 'cyan' },
  inflation: { label: '通胀', color: 'orange' },
  external: { label: '外部', color: 'purple' },
  policy: { label: '政策', color: 'gold' },
  system: { label: '系统', color: 'default' },
  macro: { label: '宏观', color: 'default' },
};

const STATUS_META: Record<CalendarStatus, { label: string; color: string }> = {
  confirmed: { label: '已确认', color: 'green' },
  scheduled: { label: '已排期', color: 'blue' },
  tentative: { label: '预计窗口', color: 'orange' },
};

function matchesFilter(event: CalendarEvent, filter: Filter): boolean {
  if (filter === 'all') return true;
  if (filter === 'macro') return event.category === 'data' || event.category === 'policy';
  return event.category === filter;
}

function shortTitle(event: CalendarEvent): string {
  if (event.category === 'policy') {
    return event.title.replace('中共中央', '').replace('（预计）', '');
  }
  if (event.category === 'system') return event.title;
  const title = event.title
    .replace(/^中国\d+月\d+日/, '')
    .replace(/^中国\d+月/, '')
    .replace(/\(.*?\)/g, '')
    .replace(/-年初至今|-单月/g, '')
    .replace(/年率|月率/g, '')
    .replace(/货币供应/g, '')
    .replace(/^\s+/, '')
    .trim();
  const aliases: [RegExp, string][] = [
    [/^外汇储备$/, '外汇储备'],
    [/^贸易帐-人民币计价$/, '贸易帐(人民币)'],
    [/^贸易帐-美元计价$/, '贸易帐(美元)'],
    [/^新增人民币贷款$/, '新增贷款'],
    [/^社会融资规模$/, '社融'],
    [/^社会消费品零售总额$/, '社零'],
    [/^规模以上工业增加值$/, '工业增加值'],
    [/^城镇固定资产投资$/, '固投'],
    [/^规模以上工业企业利润$/, '工业企业利润'],
    [/^一年期贷款市场报价利率LPR$/, '1年LPR'],
    [/^五年期贷款市场报价利率LPR$/, '5年LPR'],
    [/^中期借贷便利MLF中标利率$/, 'MLF利率'],
    [/^中期借贷便利MLF操作规模$/, 'MLF规模'],
  ];
  for (const [pattern, label] of aliases) {
    if (pattern.test(title)) return label;
  }
  return title || event.title;
}

function dateRangeLabel(event: CalendarEvent): string {
  if (!event.end_date || event.end_date === event.start_date) return '';
  return `${event.start_date} ~ ${event.end_date}`;
}

function EventRow({ event }: { event: CalendarEvent }) {
  const category = CATEGORY_META[event.category];
  const layer = LAYER_META[event.layer] ?? LAYER_META.macro;
  const status = STATUS_META[event.status] ?? { label: event.status, color: 'default' };
  const source =
    event.source_url && event.source_url.startsWith('http') ? (
      <a href={event.source_url} target="_blank" rel="noreferrer">
        来源
      </a>
    ) : event.source_url ? (
      <Link to={event.source_url}>详情</Link>
    ) : null;
  return (
    <div className="calendar-event-row">
      <div className="calendar-event-row-head">
        <Space size={4} wrap>
          {event.event_time && <Typography.Text strong>{event.event_time}</Typography.Text>}
          <Tag color={layer.color}>{layer.label}</Tag>
          {layer.label !== category.label && <Tag color={category.color}>{category.label}</Tag>}
          <Tag color={status.color}>{status.label}</Tag>
          {event.importance >= 3 && <Tag color="red">重要</Tag>}
        </Space>
        {source}
      </div>
      <Typography.Text strong>{event.title}</Typography.Text>
      {event.category === 'data' && (event.actual || event.forecast || event.previous) && (
        <div className="calendar-values">
          <span>公布 <b>{event.actual ?? '待公布'}</b></span>
          <span>预期 {event.forecast ?? '—'}</span>
          <span>前值 {event.previous ?? '—'}</span>
        </div>
      )}
      {event.why && (
        <div className="calendar-explain">
          <span className="calendar-explain-label">为什么重要</span>
          {event.why}
        </div>
      )}
      {event.watch && (
        <div className="calendar-explain">
          <span className="calendar-explain-label">看什么</span>
          {event.watch}
        </div>
      )}
      {dateRangeLabel(event) && (
        <Typography.Text type="secondary" style={{ display: 'block', fontSize: 11 }}>
          {dateRangeLabel(event)}
        </Typography.Text>
      )}
      {event.notes && event.category !== 'data' && (
        <Typography.Text type="secondary" style={{ display: 'block', fontSize: 11 }}>
          {event.notes}
        </Typography.Text>
      )}
    </div>
  );
}

export default function CalendarPage() {
  const today = dayjs();
  const screens = Grid.useBreakpoint();
  const isMobile = !screens.md;
  const rangeStart = today.startOf('month');
  const rangeEnd = today.add(60, 'day');
  const start = rangeStart.format('YYYY-MM-DD');
  const end = rangeEnd.format('YYYY-MM-DD');
  const [selected, setSelected] = useState<Dayjs>(today);
  const [month, setMonth] = useState<Dayjs>(today.startOf('month'));
  const [filter, setFilter] = useState<Filter>('macro');
  const { data, isLoading, error } = useCalendar(start, end);
  const refresh = useStartCalendarRefresh();
  const queryClient = useQueryClient();
  const refreshStatus = useCalendarRefreshStatus();
  const running = refresh.isPending || refreshStatus.data?.state === 'running';

  useEffect(() => {
    const state = refreshStatus.data?.state;
    if (state !== 'done' && state !== 'failed') return;
    queryClient.invalidateQueries({ queryKey: ['calendar'] });
  }, [refreshStatus.data?.state, queryClient]);

  const visibleEvents = useMemo(
    () => (data?.events ?? []).filter((event) => matchesFilter(event, filter)),
    [data?.events, filter],
  );
  const byStartDate = useMemo(() => {
    const map = new Map<string, CalendarEvent[]>();
    for (const event of visibleEvents) {
      const list = map.get(event.start_date) ?? [];
      list.push(event);
      map.set(event.start_date, list);
    }
    for (const list of map.values()) {
      list.sort((a, b) => (a.event_time ?? '99:99').localeCompare(b.event_time ?? '99:99'));
    }
    return map;
  }, [visibleEvents]);
  const selectedKey = selected.format('YYYY-MM-DD');
  const selectedEvents = useMemo(
    () =>
      visibleEvents.filter((event) => {
        const last = event.end_date ?? event.start_date;
        return event.start_date <= selectedKey && last >= selectedKey;
      }),
    [visibleEvents, selectedKey],
  );
  const todayKey = today.format('YYYY-MM-DD');
  const upcomingEnd = today.add(30, 'day').format('YYYY-MM-DD');
  const upcoming = visibleEvents
    .filter((event) => event.start_date >= todayKey && event.start_date <= upcomingEnd)
    .slice(0, 20);

  const monthStart = month.startOf('month');
  const gridStart = monthStart.subtract(monthStart.day(), 'day');
  const monthCells = Array.from({ length: 42 }, (_, index) => gridStart.add(index, 'day'));

  const cellRender: CalendarProps<Dayjs>['cellRender'] = (current, info) => {
    if (info.type !== 'date') return info.originNode;
    const events = byStartDate.get(current.format('YYYY-MM-DD')) ?? [];
    const macro = events.filter((event) => event.category !== 'system');
    const systemCount = events.filter((event) => event.category === 'system').length;
    return (
      <div className="calendar-cell">
        {macro.slice(0, 2).map((event) => (
          <Tooltip key={event.id} title={`${event.event_time ?? ''} ${event.title}`}>
            <div className={`calendar-event ${event.category}`}>
              {event.event_time && <span className="calendar-event-time">{event.event_time}</span>}
              <span className="calendar-event-text">{shortTitle(event)}</span>
            </div>
          </Tooltip>
        ))}
        {macro.length > 2 && <div className="calendar-more">+{macro.length - 2}</div>}
        {systemCount > 0 && <div className="calendar-system-count">系统 {systemCount}</div>}
      </div>
    );
  };

  const monthGrid = (
    <div className="mobile-calendar">
      <div className="mobile-calendar-nav">
        <Button
          size="small"
          type="text"
          icon={<LeftOutlined />}
          disabled={!monthStart.isAfter(rangeStart, 'day')}
          onClick={() => {
            const next = monthStart.subtract(1, 'month');
            setMonth(next);
            setSelected(next);
          }}
        />
        <Typography.Text strong>{month.format('YYYY年 M月')}</Typography.Text>
        <Button
          size="small"
          type="text"
          icon={<RightOutlined />}
          disabled={!monthStart.add(1, 'month').isBefore(rangeEnd, 'day')}
          onClick={() => {
            const next = monthStart.add(1, 'month');
            setMonth(next);
            setSelected(next);
          }}
        />
      </div>
      <div className="mobile-calendar-grid">
        {['日', '一', '二', '三', '四', '五', '六'].map((label) => (
          <div key={label} className="mobile-calendar-weekday">
            {label}
          </div>
        ))}
        {monthCells.map((cell) => {
          const key = cell.format('YYYY-MM-DD');
          const dayEvents = byStartDate.get(key) ?? [];
          const inMonth = cell.month() === month.month();
          const disabled = cell.isBefore(rangeStart, 'day') || cell.isAfter(rangeEnd, 'day');
          return (
            <button
              key={key}
              type="button"
              disabled={disabled}
              className={`mobile-calendar-day ${inMonth ? '' : 'outside'} ${cell.isSame(selected, 'day') ? 'selected' : ''}`}
              onClick={() => {
                setSelected(cell);
                if (!inMonth) setMonth(cell.startOf('month'));
              }}
            >
              <span>{cell.date()}</span>
              <span className="mobile-calendar-marks">
                {dayEvents.slice(0, 3).map((event) => (
                  <i key={event.id} className={`mobile-calendar-mark ${event.category}`} />
                ))}
                {dayEvents.length > 3 && <em>+</em>}
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );

  if (isLoading) return <Card loading size="small" />;
  if (error) {
    return <Alert type="error" showIcon message="系统日历加载失败" description={String(error)} />;
  }
  if (!data) {
    return <Alert type="warning" showIcon message="暂无日历数据" description="请确认后端已启动并完成数据库初始化。" />;
  }

  const syncText = data.last_synced_at ? `最近同步 ${dayjs(data.last_synced_at).format('MM-DD HH:mm')}` : '尚未同步';
  const coverageText = data.data_until ? `数据覆盖至 ${data.data_until}` : '暂无数据日期';
  const statusText =
    data.last_sync_status === 'ok'
      ? '同步正常'
      : data.last_sync_status === 'partial'
        ? '部分来源失败'
        : data.last_sync_status === 'failed'
          ? '同步失败'
          : '等待首次同步';

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card
        size="small"
        title="系统日历"
        extra={
          <Space size={8} wrap>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {syncText} · {coverageText} · {statusText}
            </Typography.Text>
            <Button
              size="small"
              icon={<ReloadOutlined />}
              loading={running}
              onClick={() => refresh.mutate()}
            >
              刷新日历
            </Button>
          </Space>
        }
      >
        <Space direction="vertical" size={10} style={{ width: '100%' }}>
          <Segmented className="calendar-filter" options={FILTERS} value={filter} onChange={(value) => setFilter(value as Filter)} />
          <Alert type="info" showIcon message={data.policy_note} />
          <Collapse
            size="small"
            items={[
              {
                key: 'guide',
                label: '怎么看这份日历',
                children: (
                  <Space direction="vertical" size={4} style={{ fontSize: 12 }}>
                    <Typography.Text>1. 日期只代表公布时点，方向要看“公布值 vs 预期值”的预期差。</Typography.Text>
                    <Typography.Text>2. 先看流动性和政策（社融/M1、LPR/MLF、政治局/中央经济工作会议），再看增长和通胀。</Typography.Text>
                    <Typography.Text>3. 单条数据不是交易信号；看公布后的即时反应，以及随后 3–5 天是否延续。</Typography.Text>
                    <Typography.Text>4. 系统任务只是 Pentad 的后台执行，不构成宏观判断，也不会改变策略节点。</Typography.Text>
                  </Space>
                ),
              },
            ]}
          />
          {refreshStatus.data?.state === 'failed' && (
            <Alert type="error" showIcon message="日历刷新失败" description={refreshStatus.data.error} />
          )}
          {refresh.isError && <Alert type="error" showIcon message="无法启动日历刷新" description={String(refresh.error)} />}
          {data.last_sync_error && data.last_sync_status !== 'ok' && (
            <Alert type="warning" showIcon message="部分数据源未更新，已保留上次成功数据" description={data.last_sync_error} />
          )}
        </Space>
      </Card>

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={16}>
          <Card size="small" title="月历" extra={<Typography.Text type="secondary" style={{ fontSize: 12 }}>点击日期查看当天事件</Typography.Text>}>
            {isMobile ? (
              monthGrid
            ) : (
              <Calendar
                value={selected}
                onSelect={setSelected}
                onPanelChange={(value) => {
                  setMonth(value.startOf('month'));
                  if (!value.isSame(selected, 'month')) setSelected(value.startOf('month'));
                }}
                validRange={[rangeStart, rangeEnd]}
                cellRender={cellRender}
                fullscreen
              />
            )}
          </Card>
        </Col>
        <Col xs={24} lg={8}>
          <Card size="small" title={selected.format('YYYY-MM-DD')}>
            {selectedEvents.length > 0 ? (
              <List
                size="small"
                dataSource={selectedEvents}
                renderItem={(event) => (
                  <List.Item style={{ paddingInline: 0 }}>
                    <EventRow event={event} />
                  </List.Item>
                )}
              />
            ) : (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="当天没有已排期事件" />
            )}
          </Card>
        </Col>
      </Row>

      <Card size="small" title="未来 30 天" extra={<Typography.Text type="secondary" style={{ fontSize: 12 }}>当前筛选：{FILTERS.find((item) => item.value === filter)?.label}</Typography.Text>}>
        {upcoming.length > 0 ? (
          <List
            size="small"
            dataSource={upcoming}
            renderItem={(event) => (
              <List.Item style={{ alignItems: 'flex-start' }}>
                <Space direction="vertical" size={2} style={{ width: '100%' }}>
                  <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                    {event.start_date}
                    {event.end_date && event.end_date !== event.start_date ? ` ~ ${event.end_date}` : ''}
                  </Typography.Text>
                  <EventRow event={event} />
                </Space>
              </List.Item>
            )}
          />
        ) : (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="未来 30 天没有事件" />
        )}
      </Card>

      <Typography.Text type="secondary" style={{ fontSize: 11 }}>
        中国数据来自 AkShare 百度经济日历（第三方，非官方）；政策会议为预计窗口；系统任务来自 Pentad 调度器。后台每 7 天自动刷新，也可手动刷新；点击「定时任务」查看完整执行逻辑。
      </Typography.Text>
    </Space>
  );
}
