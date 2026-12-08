import { DownOutlined, MenuOutlined, MoonOutlined, SunOutlined } from '@ant-design/icons';
import { Button, Divider, Drawer, Dropdown, Grid, Layout, Space, Typography, theme as antdTheme } from 'antd';
import { lazy, Suspense, useState } from 'react';
import { Link, Navigate, Route, Routes, useLocation, useParams, useSearchParams } from 'react-router-dom';
import type { StrategyView } from './pages/StrategyExecution';
import { useTheme } from './theme/themeContext';

const StrategyExecution = lazy(() => import('./pages/StrategyExecution'));
const ArchitecturePage = lazy(() => import('./pages/Architecture'));
const EtfDetail = lazy(() => import('./pages/EtfDetail'));
const EtfList = lazy(() => import('./pages/EtfList'));
const Home = lazy(() => import('./pages/Home'));
const MacroOverview = lazy(() => import('./pages/MacroOverview'));
const FactorGuide = lazy(() => import('./pages/FactorGuide'));
const MarketLessons = lazy(() => import('./pages/MarketLessons'));
const Jobs = lazy(() => import('./pages/Jobs'));
const Schedules = lazy(() => import('./pages/Schedules'));

const { Header, Content } = Layout;

const NAV_ITEMS = [
  { to: '/', label: '首页', match: (path: string) => path === '/' },
  { to: '/macro', label: '宏观', match: (path: string) => path === '/macro' },
  { to: '/strategy/today', label: '策略', match: (path: string) => path.startsWith('/strategy') || path === '/daily' },
  { to: '/factors', label: '因子说明', match: (path: string) => path === '/factors' },
  { to: '/lessons', label: '市场课', match: (path: string) => path === '/lessons' },
];

const OPS_ITEMS = [
  { to: '/etfs', label: '标的清单', match: (path: string) => path === '/etfs' || path.startsWith('/etf/') },
  { to: '/jobs', label: '数据任务', match: (path: string) => path === '/jobs' },
  { to: '/schedules', label: '定时任务', match: (path: string) => path === '/schedules' },
  { to: '/architecture', label: '数据架构', match: (path: string) => path === '/architecture' },
];

function HeaderNav() {
  const { pathname } = useLocation();
  const { token } = antdTheme.useToken();
  const activeStyle = { color: token.colorPrimary, fontWeight: 600 };
  const opsActive = OPS_ITEMS.some((item) => item.match(pathname));
  const currentOps = OPS_ITEMS.find((item) => item.match(pathname));
  return (
    <Space size={16}>
      {NAV_ITEMS.map((item) => (
        <Link key={item.to} to={item.to} style={item.match(pathname) ? activeStyle : undefined}>
          {item.label}
        </Link>
      ))}
      <Dropdown
        trigger={['click']}
        placement="bottomLeft"
        menu={{
          selectedKeys: currentOps ? [currentOps.to] : [],
          items: OPS_ITEMS.map((item) => ({
            key: item.to,
            label: <Link to={item.to}>{item.label}</Link>,
          })),
        }}
      >
        <span style={{ cursor: 'pointer', ...(opsActive ? activeStyle : {}) }}>
          运维 <DownOutlined style={{ fontSize: 10 }} />
        </span>
      </Dropdown>
    </Space>
  );
}

function MobileNav({ onNavigate }: { onNavigate: () => void }) {
  const { pathname } = useLocation();
  const { token } = antdTheme.useToken();
  const linkStyle = (active: boolean) => ({
    display: 'block',
    padding: '12px 10px',
    borderRadius: 8,
    marginBottom: 2,
    color: active ? token.colorPrimary : token.colorText,
    background: active ? token.colorPrimaryBg : undefined,
    fontWeight: active ? 600 : 400,
  });
  return (
    <Space direction="vertical" size={2} style={{ width: '100%' }}>
      <Typography.Text type="secondary" style={{ fontSize: 12, padding: '0 10px' }}>
        主菜单
      </Typography.Text>
      {NAV_ITEMS.map((item) => (
        <Link key={item.to} to={item.to} onClick={onNavigate} style={linkStyle(item.match(pathname))}>
          {item.label}
        </Link>
      ))}
      <Divider style={{ margin: '10px 0' }} />
      <Typography.Text type="secondary" style={{ fontSize: 12, padding: '0 10px' }}>
        运维
      </Typography.Text>
      {OPS_ITEMS.map((item) => (
        <Link key={item.to} to={item.to} onClick={onNavigate} style={linkStyle(item.match(pathname))}>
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
  const screens = Grid.useBreakpoint();
  const isMobile = !screens.md;
  const [navOpen, setNavOpen] = useState(false);
  const { token } = antdTheme.useToken();
  const { mode, toggle } = useTheme();
  const themeLabel = mode === 'dark' ? '切换到亮色模式' : '切换到暗色模式';
  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Header
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: isMobile ? 8 : 24,
          padding: isMobile ? '0 12px' : '0 24px',
          background: token.colorBgContainer,
          borderBottom: `1px solid ${token.colorBorderSecondary}`,
          whiteSpace: 'nowrap',
        }}
      >
        <Typography.Title level={4} style={{ margin: 0, fontSize: isMobile ? 18 : undefined }}>
          <Link to="/">Pentad</Link>
        </Typography.Title>
        {!isMobile && <HeaderNav />}
        {!isMobile && (
          <Typography.Text type="secondary" ellipsis style={{ flex: 1, minWidth: 0, textAlign: 'right' }}>
            ETF 日度复盘 · 从零准备数据
          </Typography.Text>
        )}
        <Button
          type="text"
          aria-label={themeLabel}
          title={themeLabel}
          icon={mode === 'dark' ? <SunOutlined /> : <MoonOutlined />}
          onClick={toggle}
          style={{ marginLeft: isMobile ? 'auto' : 0, fontSize: 16 }}
        />
        {isMobile && (
          <Button
            type="text"
            aria-label="打开导航"
            icon={<MenuOutlined />}
            onClick={() => setNavOpen(true)}
            style={{ fontSize: 18 }}
          />
        )}
      </Header>
      <Drawer title="Pentad · 导航" placement="right" width={280} open={navOpen} onClose={() => setNavOpen(false)}>
        <MobileNav onNavigate={() => setNavOpen(false)} />
      </Drawer>
      <Content className="app-content">
        <Suspense fallback={<div style={{ padding: 24 }}>加载中…</div>}>
          <Routes>
            <Route path="/" element={<Home />} />
            <Route path="/macro" element={<MacroOverview />} />
            <Route path="/etfs" element={<EtfList />} />
            <Route path="/etf/:code" element={<EtfDetail />} />
            <Route path="/strategy" element={<Navigate to="/strategy/today" replace />} />
            <Route path="/strategy/live" element={<LegacyLiveRedirect />} />
            <Route path="/strategy/:view" element={<StrategyRoute />} />
            <Route path="/daily" element={<LegacyDailyRedirect />} />
            <Route path="/jobs" element={<Jobs />} />
            <Route path="/schedules" element={<Schedules />} />
            <Route path="/architecture" element={<ArchitecturePage />} />
            <Route path="/factors" element={<FactorGuide />} />
            <Route path="/lessons" element={<MarketLessons />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </Suspense>
      </Content>
    </Layout>
  );
}
