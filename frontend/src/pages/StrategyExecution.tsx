import { Button, Card, Space, Tabs, Typography } from 'antd';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import BacktestPanel from '../components/daily/BacktestPanel';
import TodayPanel from '../components/daily/TodayPanel';
import TradesPanel from '../components/daily/TradesPanel';

export type StrategyView = 'today' | 'trades' | 'backtest';

const SUBNAV: { key: StrategyView; label: string }[] = [
  { key: 'today', label: '今日' },
  { key: 'trades', label: '交易记录' },
  { key: 'backtest', label: '策略对比' },
];

const SUBPATH: Record<StrategyView, string> = {
  today: '/strategy/today',
  trades: '/strategy/trades',
  backtest: '/strategy/backtest',
};

export default function StrategyExecution({ view }: { view: StrategyView }) {
  const [params] = useSearchParams();
  const navigate = useNavigate();

  const go = (nextView: StrategyView) => {
    const search = params.toString();
    navigate(`${SUBPATH[nextView]}${search ? `?${search}` : ''}`);
  };

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card size="small">
        <Space align="baseline" wrap style={{ width: '100%', justifyContent: 'space-between' }}>
          <Space align="baseline" wrap>
            <Typography.Title level={4} style={{ margin: 0 }}>
              策略
            </Typography.Title>
            <Typography.Text type="secondary">
              三策略同屏看今日 · 交易记录看每次切换 · 策略对比三策略+沪深300
            </Typography.Text>
          </Space>
          <Link to="/jobs">
            <Button size="small">数据任务 / 重建</Button>
          </Link>
        </Space>
      </Card>

      <Tabs
        activeKey={view}
        onChange={(key) => go(key as StrategyView)}
        items={SUBNAV.map((item) => ({ key: item.key, label: item.label }))}
      />

      {view === 'today' && <TodayPanel />}
      {view === 'trades' && <TradesPanel />}
      {view === 'backtest' && <BacktestPanel />}
    </Space>
  );
}
