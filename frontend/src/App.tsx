import { Layout, Space, Typography } from 'antd';
import { Link, Navigate, Route, Routes, useLocation, useParams, useSearchParams } from 'react-router-dom';
import StrategyExecution, { type StrategyView } from './pages/StrategyExecution';
import EtfDetail from './pages/EtfDetail';
import EtfList from './pages/EtfList';
import Home from './pages/Home';
import FactorGuide from './pages/FactorGuide';
import Jobs from './pages/Jobs';

const { Header, Content } = Layout;

const NAV_ITEMS = [
  { to: '/', label: '首页', match: (path: string) => path === '/' },
  { to: '/strategy/today', label: '策略', match: (path: string) => path.startsWith('/strategy') || path === '/daily' },
  { to: '/etfs', label: '标的清单', match: (path: string) => path === '/etfs' || path.startsWith('/etf/') },
  { to: '/jobs', label: '数据任务', match: (path: string) => path === '/jobs' },
  { to: '/factors', label: '因子说明', match: (path: string) => path === '/factors' },
];

const ACTIVE_STYLE = { color: '#1677ff', fontWeight: 600 };

function HeaderNav() {
  const { pathname } = useLocation();
  return (
    <Space size={16}>
      {NAV_ITEMS.map((item) => (
        <Link key={item.to} to={item.to} style={item.match(pathname) ? ACTIVE_STYLE : undefined}>
          {item.label}
        </Link>
      ))}
    </Space>
  );
}

function StrategyRoute() {
  const { view } = useParams();
  const allowed: StrategyView[] = ['today', 'trades', 'backtest'];
  // /strategy/live 是旧链接，统一落到今日。
  const current: StrategyView = view === 'live' ? 'today' : allowed.includes(view as StrategyView) ? (view as StrategyView) : 'today';
  return <StrategyExecution view={current} />;
}

function LegacyDailyRedirect() {
  const [params] = useSearchParams();
  const tab = params.get('tab');
  const view = tab === 'nodes' ? 'trades' : tab === 'history' ? 'backtest' : 'today';
  const strategy = params.get('strategy');
  return <Navigate to={`/strategy/${view}${strategy ? `?strategy=${strategy}` : ''}`} replace />;
}

function LegacyLiveRedirect() {
  const [params] = useSearchParams();
  const search = params.toString();
  return <Navigate to={`/strategy/today${search ? `?${search}` : ''}`} replace />;
}

export default function App() {
  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Header
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 24,
          background: '#fff',
          borderBottom: '1px solid #f0f0f0',
          whiteSpace: 'nowrap',
        }}
      >
        <Typography.Title level={4} style={{ margin: 0 }}>
          <Link to="/">Pentad</Link>
        </Typography.Title>
        <HeaderNav />
        <Typography.Text type="secondary" ellipsis style={{ flex: 1, minWidth: 0, textAlign: 'right' }}>
          ETF 日度复盘 · 从零准备数据
        </Typography.Text>
      </Header>
      <Content style={{ padding: 24 }}>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/etfs" element={<EtfList />} />
          <Route path="/etf/:code" element={<EtfDetail />} />
          <Route path="/strategy" element={<Navigate to="/strategy/today" replace />} />
          <Route path="/strategy/live" element={<LegacyLiveRedirect />} />
          <Route path="/strategy/:view" element={<StrategyRoute />} />
          <Route path="/daily" element={<LegacyDailyRedirect />} />
          <Route path="/jobs" element={<Jobs />} />
          <Route path="/factors" element={<FactorGuide />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Content>
    </Layout>
  );
}
