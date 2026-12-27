import { BarChartOutlined, HomeOutlined, LeftOutlined, MoonOutlined, PieChartOutlined, SunOutlined, UserOutlined } from '@ant-design/icons';
import { lazy, Suspense, type ReactNode } from 'react';
import { Navigate, Route, Routes, useLocation, useNavigate, useParams } from 'react-router-dom';
import { isDataDataset, dataLibraryPath } from '@/app/routes';
import { useTheme } from '@/theme/themeContext';
import { writeLayoutPref } from './useIsMobile';
import '@/features/mobile/mobile.css';

const MobileToday = lazy(() => import('@/features/mobile/MobileToday'));
const MobileRankings = lazy(() => import('@/features/mobile/MobileRankings'));
const MobileRecords = lazy(() => import('@/features/mobile/MobileRecords'));
const MobileMy = lazy(() => import('@/features/mobile/MobileMy'));
const EtfDetail = lazy(() => import('@/features/etfs/EtfDetailPage'));
const DocsPage = lazy(() => import('@/features/docs/DocsPage'));
const DataDictionary = lazy(() => import('@/features/dictionary/DataDictionaryPage'));

const TABS = [
  { key: 'today', path: '/m/today', label: '今天', icon: <HomeOutlined /> },
  { key: 'rankings', path: '/m/rankings', label: '排名', icon: <BarChartOutlined /> },
  { key: 'records', path: '/m/records', label: '记录', icon: <PieChartOutlined /> },
  { key: 'my', path: '/m/my', label: '我的', icon: <UserOutlined /> },
] as const;

const TAB_TITLES: Record<string, string> = {
  '/m/today': 'Pentad · 今天',
  '/m/rankings': 'Pentad · 排名',
  '/m/records': 'Pentad · 记录',
  '/m/my': 'Pentad · 我的',
};

/** 桌面版组件在移动壳里的全屏子页包装（带返回）。 */
function SubPage({ title, children }: { title: string; children: ReactNode }) {
  const navigate = useNavigate();
  return (
    <div className="m-subpage">
      <div className="m-sub-head">
        <button type="button" className="m-back" onClick={() => navigate(-1)} aria-label="返回">
          <LeftOutlined /> 返回
        </button>
        <span className="m-sub-title">{title}</span>
        <span className="m-sub-pad" />
      </div>
      <div className="m-sub-body">{children}</div>
    </div>
  );
}

function DataLibrarySub() {
  const { dataset } = useParams();
  if (!isDataDataset(dataset)) return <Navigate to={dataLibraryPath()} replace />;
  return (
    <SubPage title="数据字典">
      <DataDictionary tab="data" dataset={dataset} />
    </SubPage>
  );
}

export default function MobileShell() {
  const location = useLocation();
  const navigate = useNavigate();
  const { mode, setMode } = useTheme();
  const active = TABS.find((t) => location.pathname.startsWith(t.path))?.key ?? null;
  const title = TAB_TITLES[location.pathname] ?? 'Pentad';

  const toDesktop = () => {
    writeLayoutPref('desktop');
    window.location.reload();
  };

  return (
    <div className="m-shell">
      <header className="m-head">
        <span className="m-title">{active ? title : 'Pentad'}</span>
        <span className="m-head-actions">
          <button
            type="button"
            className="m-icon-btn"
            aria-label={mode === 'dark' ? '切换到浅色' : '切换到深色'}
            onClick={() => setMode(mode === 'dark' ? 'light' : 'dark')}
          >
            {mode === 'dark' ? <SunOutlined /> : <MoonOutlined />}
          </button>
          <button type="button" className="m-text-btn" onClick={toDesktop}>
            桌面版
          </button>
        </span>
      </header>

      <main className="m-body">
        <Suspense fallback={<div className="m-loading">加载中…</div>}>
          <Routes>
            <Route path="/" element={<Navigate to="/m/today" replace />} />
            <Route path="/m/today" element={<MobileToday />} />
            <Route path="/m/rankings" element={<MobileRankings />} />
            <Route path="/m/records" element={<MobileRecords />} />
            <Route path="/m/my" element={<MobileMy />} />
            <Route path="/dictionary/today" element={<Navigate to="/m/today" replace />} />
            <Route path="/records" element={<Navigate to="/m/records" replace />} />
            <Route path="/etf/:code" element={<SubPage title="ETF 详情"><EtfDetail /></SubPage>} />
            <Route path="/docs" element={<SubPage title="文档"><DocsPage /></SubPage>} />
            <Route path="/docs/:slug" element={<SubPage title="文档"><DocsPage /></SubPage>} />
            <Route path="/dictionary/data/:dataset" element={<DataLibrarySub />} />
            <Route path="*" element={<Navigate to="/m/today" replace />} />
          </Routes>
        </Suspense>
      </main>

      <nav className="m-tabbar" role="tablist">
        {TABS.map((tab) => (
          <button
            key={tab.key}
            type="button"
            role="tab"
            aria-selected={active === tab.key}
            className={`m-tab ${active === tab.key ? 'on' : ''}`}
            onClick={() => navigate(tab.path)}
          >
            <span className="m-tab-icon">{tab.icon}</span>
            <span className="m-tab-label">{tab.label}</span>
          </button>
        ))}
      </nav>
    </div>
  );
}
