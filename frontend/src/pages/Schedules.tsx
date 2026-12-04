import { Alert, Card, Col, Row, Space, Statistic, Table, Tag, Tooltip, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useMemo } from 'react';
import { Link } from 'react-router-dom';
import type { ScheduleTask } from '../api/types';
import { useSchedules } from '../hooks/useJobs';
import { useNow } from '../hooks/useNow';

const GROUP_META: Record<string, { label: string; color: string }> = {
  minute: { label: '每分钟', color: 'blue' },
  daily: { label: '每天 / 每晚', color: 'orange' },
  weekly: { label: '每 5 个交易日', color: 'purple' },
};

const STATE_META: Record<string, { color: string; text: string }> = {
  idle: { color: 'default', text: '待机' },
  running: { color: 'processing', text: '运行中' },
  done: { color: 'success', text: '今日已完成' },
  failed: { color: 'error', text: '失败' },
  skipped: { color: 'warning', text: '已跳过' },
  event: { color: 'geekblue', text: '跟随交易日历' },
};

const STAGE_TEXT: Record<string, string> = {
  starting: '准备中',
  calendar: '交易日历',
  daily: '日K',
  index: '指数日线',
  shares: '份额',
  core: '换仓节点',
  records: '日度记录',
  screen: '筛选快照',
  strategy: '策略实体',
};

const SCHEDULER_STATE_TEXT: Record<string, string> = {
  idle: '待机',
  running: '运行中',
  done: '最近一次成功',
  failed: '最近一次失败',
  skipped: '最近一次跳过',
};

interface PollingRow {
  key: string;
  page: string;
  name: string;
  cadence: string;
  purpose: string;
  affects: string;
}

const POLLING: PollingRow[] = [
  {
    key: 'quotes',
    page: '今日',
    name: '实时行情',
    cadence: '交易时段 15 秒；非交易时段 60 秒',
    purpose: '刷新持仓与排名现价、今日涨跌；开盘后自动切到高频。',
    affects: '只读，不写库',
  },
  {
    key: 'live',
    page: '今日',
    name: '盘中预选（轻量）',
    cadence: '交易时段 60 秒；非交易时段 5 分钟',
    purpose: '更新今日候选、持仓排名与预演动作。',
    affects: '只读，不写库',
  },
  {
    key: 'live-ranking',
    page: '今日',
    name: '全量实时排名',
    cadence: '交易时段 10 分钟；非交易时段 60 秒',
    purpose: '更新全量评分排名（约 600+ 只），用于排名表和因子拆解。',
    affects: '只读，单次约 3MB',
  },
  {
    key: 'defense',
    page: '今日',
    name: '防御篮子',
    cadence: '今日页 60 秒；其他页 5 分钟',
    purpose: '刷新 breadth60、防御候选、相关性上限与防御权重。',
    affects: '只读，不写库',
  },
  {
    key: 'kline',
    page: 'ETF 详情 / 持仓 K 线',
    name: '盘中 K 线',
    cadence: '30 秒',
    purpose: '追加当日未收盘 K 线，让持仓图和实时价格同步。',
    affects: '只读，不写库',
  },
  {
    key: 'jobs',
    page: '数据任务 / 定时任务',
    name: '任务 / 一键准备 / 调度状态',
    cadence: '任务 1.5 秒；调度状态 5 秒；一键准备运行中 1.5 秒',
    purpose: '刷新手动任务、一键准备、当前调度阶段和下次执行时间。',
    affects: '只读，不写库',
  },
  {
    key: 'etfs',
    page: '数据任务',
    name: 'ETF 覆盖率',
    cadence: '5 秒',
    purpose: '刷新在册标的、K线/份额覆盖统计与待回填数量。',
    affects: '只读，不写库',
  },
  {
    key: 'clock',
    page: '今日',
    name: '页面时钟',
    cadence: '1 秒',
    purpose: '更新时钟、交易状态和页面上的倒计时。',
    affects: '仅浏览器本地',
  },
];

function parseDateTime(value: string): number {
  return new Date(value.replace(' ', 'T')).getTime();
}

function formatDateTime(ms: number): string {
  const d = new Date(ms);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

function countdown(target: string | null, nowMs: number): string {
  if (!target) return '—';
  const diff = parseDateTime(target) - nowMs;
  if (!Number.isFinite(diff)) return '—';
  if (diff <= 0) return '等待执行';
  const total = Math.floor(diff / 1000);
  const days = Math.floor(total / 86400);
  const hours = Math.floor((total % 86400) / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = total % 60;
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${days > 0 ? `${days}天 ` : ''}${pad(hours)}:${pad(minutes)}:${pad(seconds)}`;
}

function taskLastLabel(task: ScheduleTask): string {
  if (task.id === 'tick') return '上次心跳';
  if (task.id === 'core_cycle') return '上次节点';
  return '上次完成';
}

function TasksTable({ tasks, serverNowMs }: { tasks: ScheduleTask[]; serverNowMs: number }) {
  const columns: ColumnsType<ScheduleTask> = [
    {
      title: '任务',
      dataIndex: 'name',
      width: 190,
      render: (_, task) => (
        <Space direction="vertical" size={2}>
          <Typography.Text strong>{task.name}</Typography.Text>
          <Space size={4}>
            <Tag color={GROUP_META[task.group]?.color}>{GROUP_META[task.group]?.label ?? task.group}</Tag>
            <Typography.Text code type="secondary" style={{ fontSize: 11 }}>
              {task.id}
            </Typography.Text>
          </Space>
        </Space>
      ),
    },
    {
      title: '计划',
      dataIndex: 'schedule',
      width: 230,
      render: (_, task) => (
        <Space direction="vertical" size={2}>
          <Typography.Text>{task.schedule}</Typography.Text>
          {task.schedule_note && (
            <Typography.Text type="secondary" style={{ fontSize: 11 }}>
              {task.schedule_note}
            </Typography.Text>
          )}
        </Space>
      ),
    },
    {
      title: '下次执行 / 倒计时',
      dataIndex: 'next_run',
      width: 220,
      render: (_, task) => (
        <Space direction="vertical" size={2}>
          {task.next_run ? (
            <>
              <Typography.Text>{task.next_run}</Typography.Text>
              <Typography.Text style={{ color: 'var(--pentad-blue)', fontWeight: 600 }}>
                {countdown(task.next_run, serverNowMs)}
              </Typography.Text>
            </>
          ) : (
            <Typography.Text type="secondary">
              {task.id === 'tick'
                ? '常驻运行，每 60 秒检查一次'
                : task.scheduled
                  ? '由调度器计算'
                  : '跟随每晚链，不独立触发'}
            </Typography.Text>
          )}
          {task.last_done && (
            <Typography.Text type="secondary" style={{ fontSize: 11 }}>
              {taskLastLabel(task)} {task.last_done}
            </Typography.Text>
          )}
        </Space>
      ),
    },
    {
      title: '主要作用',
      dataIndex: 'purpose',
      width: 330,
      render: (value: string) => <Typography.Text>{value}</Typography.Text>,
    },
    {
      title: '影响数据',
      dataIndex: 'affects',
      width: 260,
      render: (affects: string[]) => (
        <Space size={[4, 4]} wrap>
          {affects.map((item) => (
            <Tag key={item} style={{ marginInlineEnd: 0, fontSize: 11 }}>
              {item}
            </Tag>
          ))}
        </Space>
      ),
    },
    {
      title: '状态',
      dataIndex: 'state',
      width: 120,
      render: (_, task) => {
        const meta = STATE_META[task.state] ?? { color: 'default', text: task.state };
        const detail = task.state_detail ? STAGE_TEXT[task.state_detail] ?? task.state_detail : null;
        return (
          <Space direction="vertical" size={2}>
            <Tag color={meta.color}>{meta.text}</Tag>
            {detail && (
              <Tooltip title={detail}>
                <Typography.Text type="secondary" ellipsis style={{ maxWidth: 110, fontSize: 11 }}>
                  {detail}
                </Typography.Text>
              </Tooltip>
            )}
          </Space>
        );
      },
    },
  ];

  return (
    <Table<ScheduleTask>
      size="small"
      rowKey="id"
      columns={columns}
      dataSource={tasks}
      pagination={false}
      scroll={{ x: 1350 }}
      expandable={{
        expandRowByClick: true,
        expandedRowRender: (task) => (
          <Row gutter={[24, 12]}>
            <Col xs={24} lg={14}>
              <Typography.Text strong>执行逻辑</Typography.Text>
              <ol style={{ margin: '8px 0 0', paddingLeft: 20 }}>
                {task.steps.map((step, index) => (
                  <li key={`${task.id}-step-${index}`} style={{ marginBottom: 4 }}>
                    {step}
                  </li>
                ))}
              </ol>
            </Col>
            <Col xs={24} lg={10}>
              <Typography.Text strong>注意</Typography.Text>
              <ul style={{ margin: '8px 0 0', paddingLeft: 20 }}>
                {task.notes.map((note, index) => (
                  <li key={`${task.id}-note-${index}`} style={{ marginBottom: 4 }}>
                    {note}
                  </li>
                ))}
              </ul>
              <Typography.Text strong>完整影响范围</Typography.Text>
              <div style={{ marginTop: 6 }}>
                <Space size={[4, 4]} wrap>
                  {task.affects.map((item) => (
                    <Tag key={`${task.id}-affect-${item}`} style={{ marginInlineEnd: 0, fontSize: 11 }}>
                      {item}
                    </Tag>
                  ))}
                </Space>
              </div>
            </Col>
          </Row>
        ),
      }}
    />
  );
}

export default function Schedules() {
  const { data, dataUpdatedAt, isLoading, error } = useSchedules();
  const now = useNow(1000);

  const serverNowMs = useMemo(() => {
    if (!data?.server_now) return now.getTime();
    const elapsed = dataUpdatedAt > 0 ? Math.max(0, now.getTime() - dataUpdatedAt) : 0;
    return parseDateTime(data.server_now) + elapsed;
  }, [data?.server_now, dataUpdatedAt, now]);

  const nextTask = useMemo(() => {
    return (data?.tasks ?? [])
      .filter((task): task is ScheduleTask & { next_run: string } => Boolean(task.next_run))
      .sort((a, b) => parseDateTime(a.next_run) - parseDateTime(b.next_run))[0];
  }, [data]);

  if (isLoading) return <Card loading size="small" />;
  if (error) {
    return <Alert type="error" showIcon message="定时任务加载失败" description={String(error)} />;
  }
  if (!data) {
    return <Alert type="warning" showIcon message="暂无定时任务定义" description="请确认后端已启动并完成数据库初始化。" />;
  }

  const dailyTasks = data.tasks.filter((task) => task.group === 'daily' && task.scheduled);
  const tickTask = data.tasks.find((task) => task.id === 'tick');
  const slotSummary = dailyTasks.map((task) => `${task.short_schedule} ${task.name}`).join('、');

  const pollingColumns: ColumnsType<PollingRow> = [
    { title: '页面', dataIndex: 'page', width: 150 },
    { title: '内容', dataIndex: 'name', width: 160 },
    { title: '频率', dataIndex: 'cadence', width: 260 },
    { title: '作用', dataIndex: 'purpose' },
    { title: '影响', dataIndex: 'affects', width: 160 },
  ];

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card
        size="small"
        title="定时任务"
        extra={<Typography.Text type="secondary" style={{ fontSize: 12 }}>每 15 秒刷新状态</Typography.Text>}
      >
        <Row gutter={[16, 16]} align="middle">
          <Col xs={24} md={8}>
            <Statistic
              title="距下一次后台任务"
              value={nextTask ? countdown(nextTask.next_run, serverNowMs) : '—'}
              valueStyle={{ color: 'var(--pentad-blue)', fontSize: 24 }}
            />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {nextTask ? `${nextTask.name} · ${nextTask.next_run}` : '等待任务定义'}
            </Typography.Text>
          </Col>
          <Col xs={24} md={8}>
            <Statistic title="服务器时间" value={formatDateTime(serverNowMs)} valueStyle={{ fontSize: 17 }} />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              最近心跳 {data.scheduler.last_tick_at ?? '—'}
            </Typography.Text>
          </Col>
          <Col xs={24} md={8}>
            <Statistic
              title="自动链状态"
              value={SCHEDULER_STATE_TEXT[data.scheduler.state] ?? data.scheduler.state}
              valueStyle={{ fontSize: 17 }}
            />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {data.scheduler.slot
                ? `${data.scheduler.state === 'running' ? '当前槽位' : '最近槽位'} ${data.scheduler.slot}`
                : '无运行中槽位'}
            </Typography.Text>
          </Col>
        </Row>
      </Card>

      <Alert
        type="info"
        showIcon
        message={`行情后台只有 1 个${tickTask ? `（${tickTask.short_schedule}）` : ''}心跳 + ${dailyTasks.length} 个固定槽位`}
        description={
          <>
            {slotSummary}；没有独立的每周行情 cron。核心策略每 5 个交易日换仓，由每晚链按交易日历检测并重算。
            页面轮询只在浏览器打开时生效，不写数据库。系统日历由独立线程每 7 天刷新，见{' '}
            <Link to="/calendar">日历</Link>。
          </>
        }
      />

      <Card
        size="small"
        title="后台定时任务"
        extra={<Typography.Text type="secondary" style={{ fontSize: 12 }}>展开行查看完整执行逻辑</Typography.Text>}
      >
        <TasksTable tasks={data.tasks} serverNowMs={serverNowMs} />
        <Typography.Text type="secondary" style={{ display: 'block', marginTop: 8, fontSize: 12 }}>
          周/月账本和策略对比是读时聚合，不单独跑定时任务；本页列的是会写库或触发重算的后台任务。
        </Typography.Text>
      </Card>

      <Card size="small" title="页面轮询（浏览器内，不属于后台任务）">
        <Table<PollingRow>
          size="small"
          rowKey="key"
          columns={pollingColumns}
          dataSource={POLLING}
          pagination={false}
          scroll={{ x: 900 }}
        />
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          这些请求只在对应页面打开时运行，关闭页面即停止；只刷新展示，不写数据库，也不会改变策略账本。
        </Typography.Text>
      </Card>
    </Space>
  );
}
