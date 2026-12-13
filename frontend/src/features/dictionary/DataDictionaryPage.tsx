import { Card, Space, Tabs, Typography } from 'antd';
import { Link, useNavigate } from 'react-router-dom';
import type { DataDataset, DictionaryTab } from '@/app/routes';
import { DEFAULT_DATA_DATASET, OPS_PATH, dataLibraryPath } from '@/app/routes';
import CalendarData from '@/features/calendar/CalendarPage';
import DataLibraryPage from '@/features/dictionary/DataLibraryPage';

const PAGE_META: Record<DictionaryTab, { description: string }> = {
  calendar: {
    description: '交易日历是独立基础表：只刷新日历，不参与业务数据生成。',
  },
  data: {
    description:
      '数据字典是冷库事实集合：ETF / 宏观 / 排名 / 全天候日度只读浏览；唯一重建入口在本页。',
  },
};

/** 运维：交易日历与数据字典两个入口。 */
export default function DataDictionary({
  tab,
  dataset,
}: {
  tab: DictionaryTab;
  dataset?: DataDataset;
}) {
  const navigate = useNavigate();
  const dataDataset = dataset ?? DEFAULT_DATA_DATASET;

  const items = [
    { key: 'calendar', label: '交易日历', children: <CalendarData /> },
    {
      key: 'data',
      label: '数据字典',
      children: <DataLibraryPage dataset={dataDataset} />,
    },
  ];

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      <Card size="small" extra={<Link to={OPS_PATH}>数据链路</Link>}>
        <Typography.Text type="secondary">运维</Typography.Text>
        <Typography.Title level={4} style={{ margin: '2px 0 0' }}>
          {tab === 'calendar' ? '交易日历' : '数据字典'}
        </Typography.Title>
        <Typography.Text type="secondary">{PAGE_META[tab].description}</Typography.Text>
      </Card>
      <Tabs
        activeKey={tab}
        onChange={(key) => {
          if (key === 'data') navigate(dataLibraryPath(dataDataset));
          else navigate(`/dictionary/${key}`);
        }}
        items={items}
      />
    </Space>
  );
}
