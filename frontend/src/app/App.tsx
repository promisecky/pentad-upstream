import { Layout, Typography } from 'antd';
import { lazy, Suspense } from 'react';
import { Link, Navigate, Route, Routes, useLocation, useParams } from 'react-router-dom';
import HeaderNav from '@/app/layout/HeaderNav';
import {
  DATA_LIBRARY_PATH,
  DEFAULT_DICTIONARY_PATH,
  DOCS_PATH,
  HOME_PATH,
  LEGACY_DATA_TABS,
  OPS_PATH,
  RECORDS_PATH,
  TODAY_PATH,
  dataLibraryPath,
  isDataDataset,
  isDictionaryTab,
} from '@/app/routes';

const HomePage = lazy(() => import('@/features/home/HomePage'));
const DocsPage = lazy(() => import('@/features/docs/DocsPage'));
const DataDictionary = lazy(() => import('@/features/dictionary/DataDictionaryPage'));
const TodayPage = lazy(() => import('@/features/today/TodayPage'));
const RecordsPage = lazy(() => import('@/features/records/RecordsPage'));
const EtfDetail = lazy(() => import('@/features/etfs/EtfDetailPage'));
const PipelinePage = lazy(() => import('@/features/ops/PipelinePage'));

const { Header, Content } = Layout;
const { Text } = Typography;

export default function App() {
  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Header style={{ display: 'flex', alignItems: 'center', gap: 28, paddingInline: 20 }}>
        <Link to={HOME_PATH} style={{ color: 'inherit' }} aria-label="返回首页" title="返回首页">
          <Text strong style={{ fontSize: 18 }}>Pentad</Text>
        </Link>
        <HeaderNav />
      </Header>
      <Content style={{ padding: 16 }}>
        <Suspense fallback={null}>
          <Routes>
            <Route path={HOME_PATH} element={<HomePage />} />
            <Route path="/dictionary" element={<Navigate to={DEFAULT_DICTIONARY_PATH} replace />} />
            <Route path={TODAY_PATH} element={<TodayPage />} />
            <Route path={RECORDS_PATH} element={<RecordsPage />} />
            <Route path={DATA_LIBRARY_PATH} element={<Navigate to={dataLibraryPath()} replace />} />
            <Route path="/dictionary/data/:dataset" element={<DataLibraryRoute />} />
            <Route path="/dictionary/:tab" element={<DataDictionaryRoute />} />
            <Route path="/etf/:code" element={<EtfDetail />} />
            <Route path={OPS_PATH} element={<PipelinePage />} />
            <Route path={DOCS_PATH} element={<DocsPage />} />
            <Route path={`${DOCS_PATH}/:slug`} element={<DocsPage />} />
            <Route path="*" element={<Navigate to={HOME_PATH} replace />} />
          </Routes>
        </Suspense>
      </Content>
    </Layout>
  );
}

function DataDictionaryRoute() {
  const { tab } = useParams();
  const location = useLocation();
  const legacyDataset = tab ? LEGACY_DATA_TABS[tab] : undefined;
  if (legacyDataset) {
    return (
      <Navigate
        to={{
          pathname: dataLibraryPath(legacyDataset),
          search: location.search,
          hash: location.hash,
        }}
        replace
      />
    );
  }
  if (tab === 'data') {
    return <Navigate to={dataLibraryPath()} replace />;
  }
  if (tab === 'today') {
    return <Navigate to={TODAY_PATH} replace />;
  }
  if (!isDictionaryTab(tab)) {
    return <Navigate to={DEFAULT_DICTIONARY_PATH} replace />;
  }
  return <DataDictionary tab={tab} />;
}

function DataLibraryRoute() {
  const { dataset } = useParams();
  if (!isDataDataset(dataset)) {
    return <Navigate to={dataLibraryPath()} replace />;
  }
  return <DataDictionary tab="data" dataset={dataset} />;
}
