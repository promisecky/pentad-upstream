import { Alert, Card, Space, Table, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import type { DefenseBasket, DefenseCandidate } from '../../api/types';
import { fmtNum, fmtPct } from '../common/format';

const HARD_FLOORS = [
  ['历史长度', '最近 60 个交易日至少 50 个有效收益，且至少 8 个沪深300下跌日'],
  ['下跌捕获', '< 1；下跌日平均跌幅小于沪深300'],
  ['Beta', '< 1；对沪深300的敏感度低于宽基'],
  ['流动性', '最新交易日成交额 ≥ 5000 万（当前代码取最新日，不是 20 日均额）'],
  ['MA60', '决策日收盘价 ≥ 自身 MA60；跌破（水下）不入选，评分仍用全池'],
  ['品种排除', '排除 QDII/港股/海外/商品/黄金/债券；宽基不按名字排除'],
];

const SCORE_TERMS = [
  ['z(-下跌捕获)', '跌得越少越好'],
  ['z(下跌超额)', '下跌日相对沪深300的超额越高越好'],
  ['z(-Beta)', 'Beta 越低越好'],
  ['z(-60日波动)', '波动越低越好'],
  ['z(120日回撤)', '越接近 0（回撤越浅）越好'],
];

function CurrentExample({ data, loading, error }: { data?: DefenseBasket; loading: boolean; error: unknown }) {
  if (error) return <Alert type="error" showIcon message="当前防御候选加载失败" description={String(error)} />;
  if (loading || !data) return <Card size="small" loading />;

  const columns: ColumnsType<DefenseCandidate> = [
    { title: '排名', dataIndex: 'rank', width: 52, align: 'right' },
    {
      title: '标的',
      width: 160,
      render: (_, row) => (
        <div>
          <span>{row.code}</span>
          <div style={{ fontSize: 11, color: 'var(--pentad-muted)' }}>{row.name ?? '—'}</div>
        </div>
      ),
    },
    { title: '防御分', dataIndex: 'score', width: 78, align: 'right', render: (v: number) => fmtNum(v, 3) },
    { title: '下跌捕获', dataIndex: 'down_capture', width: 84, align: 'right', render: (v: number) => fmtNum(v, 3) },
    { title: 'Beta', dataIndex: 'beta', width: 70, align: 'right', render: (v: number) => fmtNum(v, 2) },
    {
      title: 'MA60',
      dataIndex: 'ma60_ok',
      width: 70,
      render: (v: boolean) => (v ? <Tag color="green">水上</Tag> : <Tag color="red">水下</Tag>),
    },
    { title: '最大相关', dataIndex: 'corr_max', width: 82, align: 'right', render: (v: number) => fmtNum(v, 2) },
    {
      title: '结果',
      width: 100,
      render: (_, row) =>
        row.selected ? (
          <Tag color="green">入选</Tag>
        ) : (
          <Tag color={row.status === 'MA60 水下' ? 'red' : 'default'}>{row.status}</Tag>
        ),
    },
  ];

  return (
    <Space direction="vertical" size={10} style={{ width: '100%' }}>
      <Space size={[6, 6]} wrap>
        <Tag color={data.risk ? 'volcano' : 'default'}>{data.risk ? '防御条件成立' : '防御条件未成立'}</Tag>
        <Tag>breadth60 {fmtPct(data.breadth60, 2)} / 阈值 {fmtPct(data.threshold, 0)}</Tag>
        <Tag color={data.hs300_below_ma250 ? 'red' : 'green'}>
          沪深300 {data.hs300_below_ma250 ? '在 MA250 下方' : '在 MA250 上方'}
        </Tag>
        <Tag>合格候选 {data.candidate_count}</Tag>
      </Space>

      <Typography.Text strong>当前防御篮子（若此刻已触发/在防御中）</Typography.Text>
      <Space size={[6, 6]} wrap>
        {data.picks.map((pick) => (
          <Tag key={pick.code} color="orange">
            {pick.code} {pick.name ?? ''} · {fmtPct(pick.weight, 1)} · 分 {fmtNum(pick.score, 2)}
          </Tag>
        ))}
        <Tag color="gold">
          {data.treasury.code} {data.treasury.name} · {fmtPct(data.treasury.weight, 1)}
        </Tag>
      </Space>

      <Table<DefenseCandidate>
        size="small"
        rowKey="code"
        columns={columns}
        dataSource={data.ranking.slice(0, 5)}
        pagination={false}
        scroll={{ x: 760 }}
        locale={{ emptyText: '暂无防御候选' }}
      />
      <Typography.Text type="secondary" style={{ fontSize: 11 }}>
        相关性按 120 日收益的绝对相关性计算；MA60 水下先跳过，与已选标的相关性 &gt; {data.corr_cap} 再跳过，
        所以最终 top3 不一定是防御分前三名。当前防御期权益总仓位 {fmtPct(data.equity_weight, 0)}，其余为国债。
      </Typography.Text>
    </Space>
  );
}

/** 防御 ETF 筛选独立说明页：触发条件、硬底线、打分、相关性与权重。 */
export default function DefenseScreeningGuide({
  data,
  loading,
  error,
}: {
  data?: DefenseBasket;
  loading: boolean;
  error: unknown;
}) {
  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card size="small" title="什么时候启用防御">
        <Space direction="vertical" size={8}>
          <Typography.Text>
            进入：<Typography.Text code>breadth60 &lt; 30%</Typography.Text> 且{' '}
            <Typography.Text code>沪深300 &lt; MA250</Typography.Text>，在任意交易日收盘确认。
          </Typography.Text>
          <Typography.Text>
            退出：<Typography.Text code>breadth60 ≥ 30%</Typography.Text> 或{' '}
            <Typography.Text code>沪深300 ≥ MA250</Typography.Text>，且只能在 5 日节点复核。
          </Typography.Text>
          <Typography.Text type="secondary">
            触发后锁到下一个节点，节点之间不因为单日反弹恢复。防御期不是空仓，而是 40% 动态权益 + 60% 国债。
          </Typography.Text>
        </Space>
      </Card>

      <Card size="small" title="第一步：候选池">
        <Space direction="vertical" size={4}>
          <Typography.Text>· 从境内 A 股权益 ETF 中选，排除 QDII、港股、海外、商品、黄金、债券。</Typography.Text>
          <Typography.Text>· <Typography.Text strong>不按名字排除宽基</Typography.Text>：宽基只要通过硬底线也可以入选。</Typography.Text>
          <Typography.Text>· 国债 511010 不参与权益候选，只在组合里固定占 60%。</Typography.Text>
          <Typography.Text type="secondary">
            所以“防御 ETF”不等于“红利/低波 ETF”；名字像防御只是主题标签，最终由下跌捕获、Beta、波动和相关性决定。
          </Typography.Text>
        </Space>
      </Card>

      <Card size="small" title="第二步：硬底线（不通过直接淘汰）">
        <Table
          size="small"
          rowKey={(row) => row[0]}
          pagination={false}
          columns={[
            { title: '条件', dataIndex: 0, width: 120 },
            { title: '要求', dataIndex: 1 },
          ]}
          dataSource={HARD_FLOORS}
        />
      </Card>

      <Card size="small" title="第三步：防御分">
        <Typography.Paragraph code style={{ fontSize: 12 }}>
          score = [ z(-下跌捕获) + z(下跌超额) + z(-Beta) + z(-60日波动) + z(120日回撤) ] / 5
        </Typography.Paragraph>
        <Table
          size="small"
          rowKey={(row) => row[0]}
          pagination={false}
          columns={[
            { title: '分项', dataIndex: 0, width: 180 },
            { title: '含义', dataIndex: 1 },
          ]}
          dataSource={SCORE_TERMS}
        />
        <Typography.Paragraph type="secondary" style={{ marginTop: 8, marginBottom: 0 }}>
          z 是当日候选池内的截面 rank-z（把排名压到约 -1 到 +1），不是原始值；五项等权平均，所以没有哪一项可以单独决定结果。
        </Typography.Paragraph>
      </Card>

      <Card size="small" title="第四步：相关性去重，取 top3">
        <Space direction="vertical" size={4}>
          <Typography.Text>· 按防御分从高到低遍历候选。</Typography.Text>
          <Typography.Text>· MA60 水下的候选跳过；评分仍用全池，不改变其他标的的分数。</Typography.Text>
          <Typography.Text>· 与已选标的的 120 日绝对相关性 &gt; 0.80 就跳过。</Typography.Text>
          <Typography.Text>· 最多选 3 只；所以会出现“分数更高但因 MA60 水下或高相关被跳过”的情况。</Typography.Text>
          <Typography.Text type="secondary">
            目的不是选三只分数最高的，而是选三只“抗跌逻辑不完全重复”的。
          </Typography.Text>
        </Space>
      </Card>

      <Card size="small" title="第五步：权重与国债">
        <Space direction="vertical" size={4}>
          <Typography.Text>· 权益总仓位 40%，按 1/60日波动 分配。</Typography.Text>
          <Typography.Text>· 单只权益不超过组合的 20%（即权益仓位的 50%），超出部分再分配。</Typography.Text>
          <Typography.Text>· 剩余 60% 买入国债 511010。</Typography.Text>
          <Typography.Text type="secondary">
            40/60 是回测后的经验折中，不是理论最优；它优先控制回撤，不保证收益最大化。
          </Typography.Text>
        </Space>
      </Card>

      <Card size="small" title="当前示例">
        <CurrentExample data={data} loading={loading} error={error} />
      </Card>

      <Card size="small" title="边界与风险">
        <Space direction="vertical" size={4}>
          <Typography.Text>· 防御期权益仍是权益，不保证不亏；国债也会有小幅波动。</Typography.Text>
          <Typography.Text>· 相关性去重会让最终 top3 与防御分前三不一致，这不是 bug。</Typography.Text>
          <Typography.Text>· 防御触发由 fact_macro_daily.risk_condition 日度生成；触发日篮子按 ≤ 触发日的数据计算，不使用未来数据。</Typography.Text>
          <Typography.Text>· 流动性当前取最新日成交额 ≥ 5000 万，不是 20 日均额；页面旧文案已按实际代码修正。</Typography.Text>
          <Typography.Text>· 2015–2017 仅展示，不作为正式评估结论。</Typography.Text>
        </Space>
      </Card>
    </Space>
  );
}
