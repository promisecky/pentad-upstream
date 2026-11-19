import { Alert, Button, Card, Progress, Space, Table, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import type { BootstrapStage } from '../../api/types';
import { useBootstrap, useStartBootstrap } from '../../hooks/useJobs';

const STAGE_TAG: Record<BootstrapStage['state'], { color: string; text: string }> = {
  pending: { color: 'default', text: '待开始' },
  running: { color: 'processing', text: '进行中' },
  done: { color: 'success', text: '已完成' },
  failed: { color: 'error', text: '失败' },
};

const COLUMNS: ColumnsType<BootstrapStage> = [
  { title: '阶段', dataIndex: 'label', width: 110 },
  {
    title: '状态',
    dataIndex: 'state',
    width: 90,
    render: (state: BootstrapStage['state']) => (
      <Tag color={STAGE_TAG[state].color}>{STAGE_TAG[state].text}</Tag>
    ),
  },
  {
    title: '进度 / 结果',
    dataIndex: 'detail',
    render: (detail: string | null, row) =>
      detail ?? (row.total > 0 ? `${row.done} / ${row.total}` : '—'),
  },
];

/** 空库一键准备: 按依赖顺序跑通日度复盘所需全部数据, 失败停在出错阶段, 重跑只补缺口。 */
export default function BootstrapCard() {
  const status = useBootstrap();
  const start = useStartBootstrap();
  const data = status.data;
  const running = data?.state === 'running';
  const percent = data?.percent ?? 0;

  return (
    <Card
      size="small"
      title="一键准备日度复盘数据"
      extra={
        <Space>
          {data && data.state !== 'idle' && (
            <Tag color={running ? 'processing' : data.state === 'done' ? 'success' : 'error'}>
              {running ? '运行中' : data.state === 'done' ? '已完成' : '失败'}
            </Tag>
          )}
          <Button type="primary" loading={start.isPending || running} onClick={() => start.mutate()}>
            {data?.state === 'idle' || data?.state === 'failed' ? '开始准备' : '重新执行'}
          </Button>
        </Space>
      }
    >
      <Space direction="vertical" size={12} style={{ width: '100%' }}>
        <Typography.Text type="secondary">
          空库也能从这里起步: 先装载代码库自带的预热快照(历史日K/份额/指数基线), 再在线刷新 ETF 清单 →
          交易日历 → 日K 增量 → 指数增量 → 份额增量 → 份额折算甄别 → core8 换仓节点 → 日度记录。
          每步幂等, 中断/限流后重新执行只会补缺失部分。
        </Typography.Text>
        <Progress percent={percent} status={running ? 'active' : data?.state === 'failed' ? 'exception' : undefined} />
        {data?.started_at && (
          <Typography.Text type="secondary">
            开始 {data.started_at}
            {data.finished_at ? ` · 结束 ${data.finished_at}` : ''}
          </Typography.Text>
        )}
        {data?.error && <Alert type="error" showIcon message="准备中断" description={data.error} />}
        {start.isError && <Alert type="error" showIcon message="启动失败" description={String(start.error)} />}
        <Table
          size="small"
          rowKey="key"
          pagination={false}
          columns={COLUMNS}
          dataSource={data?.stages ?? []}
          loading={status.isLoading}
        />
      </Space>
    </Card>
  );
}
