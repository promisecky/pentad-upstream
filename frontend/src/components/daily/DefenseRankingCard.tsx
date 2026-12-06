import { Alert, Button, Card, Input, Space, Table, Tag, Tooltip, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useMemo, useState } from 'react';
import type { CoreFactor, DefenseBasket, DefenseCandidate, RealtimeQuote } from '../../api/types';
import { fmtNum, fmtPct, fmtSignedPct, returnColor } from '../common/format';
import ExpandedKline from './ExpandedKline';
import FactorDetailTable from './FactorDetailTable';

function shortName(name?: string | null, max = 10) {
  if (!name) return '';
  return name.length > max ? `${name.slice(0, max)}…` : name;
}

function corrWithText(row: DefenseCandidate, names: Map<string, string | null>): string | null {
  if (!row.corr_with) return null;
  const name = names.get(row.corr_with);
  return `${row.corr_with}${name ? ` ${shortName(name)}` : ''}`;
}

function resultTag(row: DefenseCandidate, names: Map<string, string | null>) {
  const withText = corrWithText(row, names);
  if (row.selected) {
    return (
      <Space size={4} wrap>
        <Tag color="green">入选</Tag>
        {row.corr_with && (
          <Typography.Text type="secondary" style={{ fontSize: 11 }}>
            与 {row.corr_with} {fmtNum(row.corr_max, 2)}
          </Typography.Text>
        )}
      </Space>
    );
  }
  if (row.status.startsWith('相关性')) {
    return (
      <Tooltip title={withText ? `与 ${withText} 相关 ${fmtNum(row.corr_max, 2)}；${row.status}` : row.status}>
        <Tag color="orange">
          {row.corr_with ?? '相关'} {fmtNum(row.corr_max, 2)}
        </Tag>
      </Tooltip>
    );
  }
  return <Tag>{row.status}</Tag>;
}

function defenseFactors(row: DefenseCandidate): CoreFactor[] {
  const parts = row.score_parts;
  if (!parts) return [];
  return [
    {
      key: 'down_capture',
      label: '下跌捕获',
      kind: 'num',
      value: row.down_capture,
      z: parts.down_capture,
      weight: 0.2,
      contrib: Number((parts.down_capture * 0.2).toFixed(4)),
    },
    {
      key: 'down_excess',
      label: '下跌超额',
      kind: 'pct',
      value: row.down_excess,
      z: parts.down_excess,
      weight: 0.2,
      contrib: Number((parts.down_excess * 0.2).toFixed(4)),
    },
    {
      key: 'beta',
      label: 'Beta',
      kind: 'num',
      value: row.beta,
      z: parts.beta,
      weight: 0.2,
      contrib: Number((parts.beta * 0.2).toFixed(4)),
    },
    {
      key: 'vol',
      label: '60日波动',
      kind: 'pct',
      value: row.vol,
      z: parts.vol,
      weight: 0.2,
      contrib: Number((parts.vol * 0.2).toFixed(4)),
    },
    {
      key: 'dd120',
      label: '120日回撤',
      kind: 'pct',
      value: row.dd120,
      z: parts.dd120,
      weight: 0.2,
      contrib: Number((parts.dd120 * 0.2).toFixed(4)),
    },
  ];
}

function details(row: DefenseCandidate, names: Map<string, string | null>) {
  const withText = corrWithText(row, names);
  return (
    <Space direction="vertical" size={6} style={{ width: '100%' }}>
      <Space size={20} wrap style={{ fontSize: 12 }}>
        <span>主题：{row.theme}</span>
        <span>最大相关：{withText ? `${withText} ${fmtNum(row.corr_max, 2)}` : '—'}</span>
        <span>最新成交额：{fmtNum(row.amount_yi, 2)} 亿</span>
        <span>状态：{row.status}</span>
      </Space>
      <FactorDetailTable
        factors={defenseFactors(row)}
        formula="防御分 = 五项截面分均值；截面分越高越好，和原始策略分不是同一口径。"
      />
    </Space>
  );
}

/** 防御策略全量排名：硬底线后的候选全部可搜索/分页；盘中价格实时，指标按日频数据。 */
export default function DefenseRankingCard({
  data,
  quotes,
  currentHoldings,
  currentState,
  loading,
  error,
  nodeDate,
  entryDateByCode,
}: {
  data?: DefenseBasket;
  quotes?: Record<string, RealtimeQuote>;
  currentHoldings?: Array<{ code: string; name: string | null; weight: number }>;
  currentState?: 'normal' | 'cash' | 'defense' | null;
  loading: boolean;
  error: unknown;
  nodeDate?: string | null;
  entryDateByCode: Map<string, string | null>;
}) {
  const [keyword, setKeyword] = useState('');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const filtered = useMemo(() => {
    const rows = data?.ranking ?? [];
    const text = keyword.trim().toLowerCase();
    if (!text) return rows;
    return rows.filter((row) => `${row.code} ${row.name ?? ''} ${row.theme}`.toLowerCase().includes(text));
  }, [data, keyword]);
  const pctOf = (row: DefenseCandidate) => quotes?.[row.code]?.pct ?? row.last_pct ?? null;
  const comparePct = (a: DefenseCandidate, b: DefenseCandidate) => {
    const av = pctOf(a);
    const bv = pctOf(b);
    if (av == null && bv == null) return 0;
    if (av == null) return -1;
    if (bv == null) return 1;
    return av - bv;
  };
  const currentEquity = (currentHoldings ?? []).filter((row) => row.code !== '511010');
  const currentCodes = new Set(currentEquity.map((row) => row.code));
  const selectedCodes = new Set((data?.ranking ?? []).filter((row) => row.selected).map((row) => row.code));
  const previewIn = (data?.ranking ?? []).filter((row) => row.selected && !currentCodes.has(row.code));
  const previewOut = currentEquity.filter((row) => !selectedCodes.has(row.code));
  const rankByCode = new Map((data?.ranking ?? []).map((row) => [row.code, row.rank]));
  const nameByCode = useMemo(() => {
    const map = new Map<string, string | null>();
    for (const row of data?.ranking ?? []) map.set(row.code, row.name);
    for (const pick of data?.picks ?? []) map.set(pick.code, pick.name);
    return map;
  }, [data]);

  if (error) {
    return <Alert type="error" showIcon message="防御策略排名加载失败" description={String(error)} />;
  }

  const columns: ColumnsType<DefenseCandidate> = [
    {
      title: '排名',
      width: 64,
      render: (_, row) => <Tag color={row.selected ? 'green' : 'blue'}>{row.rank}</Tag>,
    },
    { title: '代码', dataIndex: 'code', width: 78 },
    {
      title: '名称',
      dataIndex: 'name',
      width: 130,
      render: (name: string | null | undefined, row: DefenseCandidate) => name ?? row.code,
    },
    { title: '防御分', dataIndex: 'score', width: 76, align: 'right', render: (v: number) => fmtNum(v, 3) },
    {
      title: '今日涨跌',
      key: 'pct',
      width: 96,
      align: 'right',
      sorter: comparePct,
      sortDirections: ['descend', 'ascend'],
      render: (_, row) => {
        const pct = pctOf(row);
        return <span style={{ color: returnColor(pct) }}>{fmtSignedPct(pct)}</span>;
      },
    },
    {
      title: (
        <Tooltip title="下跌捕获 < 1 表示跌得比沪深300少；越小越抗跌。">
          <span>下跌捕获</span>
        </Tooltip>
      ),
      dataIndex: 'down_capture',
      width: 78,
      align: 'right',
      render: (v: number) => fmtNum(v, 3),
    },
    {
      title: (
        <Tooltip title="下跌日相对沪深300的超额收益；正值表示跑赢。">
          <span>下跌超额</span>
        </Tooltip>
      ),
      dataIndex: 'down_excess',
      width: 78,
      align: 'right',
      render: (v: number) => <span style={{ color: returnColor(v) }}>{fmtSignedPct(v)}</span>,
    },
    {
      title: (
        <Tooltip title="入选结果，以及和谁的相关性触发了跳过。">
          <span>结果 / 相关</span>
        </Tooltip>
      ),
      width: 150,
      render: (_, row) => resultTag(row, nameByCode),
    },
  ];

  return (
    <Card
      size="small"
      title={
        <Space size={8} wrap>
          <span>防御策略排名</span>
          <Tag color={data?.risk ? 'orange' : 'default'}>{data?.risk ? '防御中' : '未触发'}</Tag>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            全量候选
          </Typography.Text>
        </Space>
      }
      extra={
        <Space size={8} wrap>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {data?.as_of ? `指标 ${data.as_of}` : '—'} · 候选 {data?.candidate_count ?? '—'} · 相关上限{' '}
            {data?.corr_cap ?? '—'} · 流动性门槛{' '}
            {data?.liquidity_cutoff_yi != null ? `${fmtNum(data.liquidity_cutoff_yi, 3)} 亿` : '—'}
          </Typography.Text>
        </Space>
      }
    >
      <Space size={6} wrap style={{ marginBottom: 8 }}>
        <Input.Search
          allowClear
          size="small"
          value={keyword}
          placeholder="搜索代码/名称/主题"
          style={{ width: 240 }}
          onSearch={(value) => {
            setKeyword(value);
            setPage(1);
          }}
          onChange={(event) => {
            setKeyword(event.target.value);
            setPage(1);
          }}
        />
        {keyword && (
          <Button
            size="small"
            onClick={() => {
              setKeyword('');
              setPage(1);
            }}
          >
            清除筛选
          </Button>
        )}
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {keyword ? `已按“${keyword}”筛选` : '支持全量搜索'}
        </Typography.Text>
      </Space>
      <Space direction="vertical" size={4} style={{ width: '100%', marginBottom: 8 }}>
        <Space size={[4, 4]} wrap>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>本节点入选</Typography.Text>
          {(data?.picks ?? []).length > 0 ? (
            data!.picks.map((pick) => {
              const rank = rankByCode.get(pick.code);
              return (
                <Tag key={`selected-${pick.code}`} color="green">
                  {pick.code} {shortName(pick.name)} #{rank ?? '—'} · 分 {fmtNum(pick.score, 3)}
                </Tag>
              );
            })
          ) : (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>—</Typography.Text>
          )}
        </Space>
        <Space size={[4, 4]} wrap>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>当前防御持仓</Typography.Text>
          {currentState === 'defense' && currentEquity.length > 0 ? (
            currentEquity.map((row) => {
              const rank = rankByCode.get(row.code);
              return (
                <Tag key={row.code} color={selectedCodes.has(row.code) ? 'green' : 'orange'}>
                  {row.code} {shortName(row.name)} {fmtPct(row.weight, 0)}
                  {rank != null ? ` · #${rank}` : ''}
                </Tag>
              );
            })
          ) : (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {currentState === 'defense' ? '切换中 / 暂无权益' : '当前正常，未持有防御篮子'}
            </Typography.Text>
          )}
          {currentState === 'defense' && <Tag color="orange">国债 60%</Tag>}
        </Space>
        <Space size={[4, 4]} wrap>
          <Tooltip title="只按最新排名预览；防御触发后锁到下一节点，盘中不调仓。">
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>下一节点预览</Typography.Text>
          </Tooltip>
          {currentState !== 'defense' ? (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {data?.risk ? '风险成立：收盘确认后次日买入下方 top3 + 国债。' : '风险未成立，继续沿用原始策略。'}
            </Typography.Text>
          ) : !data?.risk ? (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>风险已解除，下一节点恢复原始策略。</Typography.Text>
          ) : previewIn.length === 0 && previewOut.length === 0 ? (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>当前防御持仓与候选一致，下一节点预计不变。</Typography.Text>
          ) : (
            <>
              {previewIn.length > 0 && (
                <span style={{ fontSize: 12 }}>
                  调入：
                  {previewIn.map((row) => (
                    <Tag key={row.code} color="red" style={{ marginInlineStart: 4 }}>
                      {row.code} {shortName(row.name)}
                    </Tag>
                  ))}
                </span>
              )}
              {previewOut.length > 0 && (
                <span style={{ fontSize: 12 }}>
                  调出：
                  {previewOut.map((row) => (
                    <Tag key={row.code} color="green" style={{ marginInlineStart: 4 }}>
                      {row.code} {shortName(row.name)}
                    </Tag>
                  ))}
                </span>
              )}
            </>
          )}
        </Space>
      </Space>
      <Table<DefenseCandidate>
        size="small"
        rowKey="code"
        loading={loading}
        columns={columns}
        dataSource={filtered}
        pagination={{
          current: page,
          pageSize,
          showSizeChanger: true,
          pageSizeOptions: ['20', '50', '100'],
          showTotal: (total) => `共 ${total} 只`,
          onChange: (nextPage, nextSize) => {
            setPage(nextPage);
            setPageSize(nextSize);
          },
        }}
        scroll={{ x: 760 }}
        onChange={(_pagination, _filters, _sorter, extra) => {
          if (extra.action === 'sort') setPage(1);
        }}
        locale={{ emptyText: keyword ? '没有匹配的 ETF' : '暂无防御候选' }}
        rowClassName={(row) => (row.selected ? 'daily-row-active' : '')}
        onRow={() => ({ style: { cursor: 'pointer' } })}
        expandable={{
          expandedRowRender: (row) => {
            const held = entryDateByCode.has(row.code);
            return (
              <Space direction="vertical" size={12} style={{ width: '100%' }}>
                {details(row, nameByCode)}
                <ExpandedKline
                  code={row.code}
                  nodeDate={held ? nodeDate : (data?.as_of ?? nodeDate)}
                  entryDate={entryDateByCode.get(row.code) ?? data?.as_of ?? nodeDate}
                />
              </Space>
            );
          },
          rowExpandable: () => true,
          expandRowByClick: true,
        }}
      />
      <Typography.Text type="secondary" style={{ fontSize: 11, display: 'block', marginTop: 8 }}>
        硬底线后按防御分排序；与已选正相关 &gt; {data?.corr_cap ?? 0.8} 的候选跳过，最多 top3，入选行可能排在后面。
        防御分看下跌捕获/Beta/波动/回撤，和原始策略分不是同一口径；指标按日频数据，盘中价格实时。
      </Typography.Text>
    </Card>
  );
}
