import { Alert, Button, Card, Popconfirm, Progress, Space, Tabs, Typography } from 'antd';
import { useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import HistoryPanel from '../components/daily/HistoryPanel';
import NodePanel from '../components/daily/NodePanel';
import StrategySwitcher from '../components/daily/StrategySwitcher';
import type { StrategyKey } from '../components/daily/StrategyNodeDetail';
import TodayPanel from '../components/daily/TodayPanel';
import { useDailyDays, useDailyStatus, useRebuildDaily } from '../hooks/useDailyPick';

export type StrategyView = 'live' | 'trades' | 'backtest';

const SUBNAV: { key: StrategyView; label: string }[] = [
  { key: 'live', label: '实时变化' },
  { key: 'trades', label: '交易记录' },
  { key: 'backtest', label: '策略回测' },
];

const SUBPATH: Record<StrategyView, string> = {
  live: '/strategy/live',
  trades: '/strategy/trades',
  backtest: '/strategy/backtest',
};

function strategyFrom(params: URLSearchParams): StrategyKey {
  const value = params.get('strategy');
  return value === 'gated' || value === 'defense' ? value : 'core';
}

export default function StrategyExecution({ view }: { view: StrategyView }) {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const strategy = strategyFrom(params);
  const days = useDailyDays();
  const status = useDailyStatus();
  const rebuild = useRebuildDaily();
  const queryClient = useQueryClient();
  const running = status.data?.state === 'running';

  useEffect(() => {
    if (status.data?.state !== 'done') return;
    queryClient.invalidateQueries({ queryKey: ['daily'] });
    queryClient.invalidateQueries({ queryKey: ['strategy'] });
  }, [status.data?.state, queryClient]);

  const go = (nextView: StrategyView, nextStrategy: StrategyKey = strategy) => {
    navigate(`${SUBPATH[nextView]}?strategy=${nextStrategy}`);
  };

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card size="small">
        <Space direction="vertical" size={8} style={{ width: '100%' }}>
          <Space align="baseline" wrap>
            <Typography.Title level={4} style={{ margin: 0 }}>
              策略执行
            </Typography.Title>
            <Typography.Text type="secondary">
              5 日节点调仓 · 年线门控 · 动态防御；实时变化看今天，交易记录看每次切换，策略回测看长期差异
            </Typography.Text>
          </Space>
          <Space wrap>
            <Typography.Text type="secondary">共 {days.data?.length ?? 0} 个交易日已记录</Typography.Text>
            <Popconfirm
              title="重算全部日度记录？"
              description="覆盖 2015-01-05 至最新交易日，全量重算约 15 分钟；持仓读取交易记录中的换仓结果。"
              onConfirm={() => rebuild.mutate()}
              disabled={running}
            >
              <Button type="primary" loading={rebuild.isPending || running} disabled={running}>
                {running ? '重算中' : '重算全部'}
              </Button>
            </Popconfirm>
          </Space>
          {running && (
            <Progress
              status="active"
              percent={status.data?.total ? Math.floor(((status.data.done ?? 0) / status.data.total) * 100) : 0}
              format={() => `${status.data?.done ?? 0}/${status.data?.total ?? 0}`}
            />
          )}
          {running && <Typography.Text type="secondary">{status.data?.msg}</Typography.Text>}
          {status.data?.state === 'failed' && <Alert type="error" showIcon message={status.data.error} />}
        </Space>
      </Card>

      <StrategySwitcher value={strategy} onChange={(v) => go(view, v)} />

      <Tabs
        activeKey={view}
        onChange={(key) => go(key as StrategyView)}
        items={SUBNAV.map((item) => ({ key: item.key, label: item.label }))}
      />

      {view === 'live' && <TodayPanel strategy={strategy} />}
      {view === 'trades' && <NodePanel strategy={strategy} />}
      {view === 'backtest' && <HistoryPanel strategy={strategy} />}
    </Space>
  );
}
