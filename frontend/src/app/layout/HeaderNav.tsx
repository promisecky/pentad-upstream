import { DownOutlined } from '@ant-design/icons';
import { Dropdown, Space } from 'antd';
import { Link, useLocation } from 'react-router-dom';
import { DOCS_PATH, FLOWS_PATH, RECORDS_PATH, SCHEDULE_PATH, TODAY_PATH, dataLibraryPath } from '@/app/routes';

function navStyle(active: boolean) {
  return {
    color: active ? '#fff' : 'rgba(255,255,255,0.65)',
    fontWeight: active ? 600 : 400,
    textDecoration: 'none',
    cursor: 'pointer',
  };
}

export default function HeaderNav() {
  const { pathname } = useLocation();
  const todayActive = pathname === TODAY_PATH || pathname.startsWith(`${TODAY_PATH}/`);
  const recordsActive =
    pathname === RECORDS_PATH || pathname.startsWith(`${RECORDS_PATH}/`);
  const flowsActive = pathname === FLOWS_PATH || pathname.startsWith(`${FLOWS_PATH}/`);
  const opsActive =
    !todayActive &&
    !recordsActive &&
    !flowsActive &&
    (pathname.startsWith('/dictionary') ||
      pathname.startsWith('/etf/') ||
      pathname.startsWith('/ops'));
  const docsActive = pathname === DOCS_PATH || pathname.startsWith(`${DOCS_PATH}/`);

  return (
    <Space size={24}>
      <Link to={TODAY_PATH} style={navStyle(todayActive)}>
        今日
      </Link>
      <Link to={RECORDS_PATH} style={navStyle(recordsActive)}>
        记录
      </Link>
      <Dropdown
        trigger={['click']}
        menu={{
          items: [
            {
              key: 'calendar',
              label: <Link to="/dictionary/calendar">交易日历</Link>,
            },
            {
              key: 'data',
              label: <Link to={dataLibraryPath('etfs')}>数据字典</Link>,
            },
            {
              key: 'schedule',
              label: <Link to={SCHEDULE_PATH}>定时任务</Link>,
            },
          ],
        }}
      >
        <span style={navStyle(opsActive)}>
          运维 <DownOutlined style={{ fontSize: 10 }} />
        </span>
      </Dropdown>
      <Link to={FLOWS_PATH} style={navStyle(flowsActive)}>
        份额
      </Link>
      <Link to={DOCS_PATH} style={navStyle(docsActive)}>
        文档
      </Link>
    </Space>
  );
}
