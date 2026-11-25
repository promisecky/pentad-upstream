import { Alert, Card, Col, Row, Space, Statistic, Steps, Tabs, Tag, Typography } from 'antd';
import { useSearchParams } from 'react-router-dom';
import FactorPanel from '../components/daily/FactorPanel';
import BreadthGuide from '../components/factors/BreadthGuide';
import DefenseScreeningGuide from '../components/factors/DefenseScreeningGuide';
import { useDefenseBasket } from '../hooks/useDailyPick';

const PIPELINE = [
  { title: '取数', description: '日K 截止 T；份额严格早于 T（T-1）' },
  { title: '漏斗', description: '指数型股票 → A股 → ≥62根K线 → 有份额 → 规模≥2亿' },
  { title: '评分', description: '启用因子当日截面 rank_z 加权求和' },
  { title: '换仓', description: '每 5 个交易日一个节点；前 15 名内继续持有' },
  { title: '结算', description: '决策日收盘同时卖出与买入；排名也只用 T-1 份额' },
];

function CoreFactorContent() {
  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card size="small">
        <Space direction="vertical" size={10} style={{ width: '100%' }}>
          <Space align="baseline" wrap>
            <Typography.Title level={4} style={{ margin: 0 }}>
              因子与系统说明
            </Typography.Title>
            <Typography.Text type="secondary">
              全市场 ETF 日度截面打分 · 每 5 个交易日换仓 · 持有 5 只 · 缓冲带到第 15 名
            </Typography.Text>
          </Space>
          <Steps size="small" responsive current={-1} items={PIPELINE} />
        </Space>
      </Card>

      <Row gutter={[12, 12]}>
        {[
          ['5', '个交易日', '一个换仓节点'],
          ['5', '只持仓', '等权，最多 5 个槽位'],
          ['15', '名缓冲带', '已持有跌出前 15 才卖'],
          ['2 亿', '规模门槛', '收盘 × 份额 ≥ 2 亿'],
          ['62', '根最少 K 线', '不足则不进入评分池'],
          ['T-1', '份额口径', '排名与目标都只用前一日份额'],
        ].map(([value, suffix, label]) => (
          <Col xs={12} md={8} xl={4} key={label}>
            <Card size="small">
              <Statistic title={label} value={value} suffix={<Typography.Text type="secondary">{suffix}</Typography.Text>} />
            </Card>
          </Col>
        ))}
      </Row>

      <Card size="small" title="换仓与结算规则">
        <Space direction="vertical" size={6}>
          <Typography.Text>
            节点日 T：策略分和目标都只用 <Tag>T-1 份额</Tag>，因为 T 日份额要到 T+1 才发布。
            周四下午按这份排名决定买卖，节点日收盘同时完成卖出和买入；不再等待周五凌晨的 T 日份额重算目标。
            持仓在节点之间不变，日度记录只是逐日跟踪这批持仓的 T+1 收益。
          </Typography.Text>
          <Typography.Text type="secondary">
            已持有名字只要仍在 T-1 排名前 15，就继续留在缓冲带；空位按同一份排名补足。缓冲带是为了降低换手，不是每天追最强 5 只。
          </Typography.Text>
          <Typography.Text type="secondary">
            口径提示：研究回测、策略实体和交易账本现在统一为“决策日收盘同时再平衡”，且排名只用 T-1 份额。
            因此周四下午看到的下一节点预览，就是正式回测使用的同一份决策。
          </Typography.Text>
        </Space>
      </Card>

      <Alert
        type="info"
        showIcon
        message="系统边界（先看这里，再看因子）"
        description={
          <Space direction="vertical" size={2}>
            <span>· 2015-2017 年候选池常低于 20 只，rank_z 会全员归零，这三年不作为有效样本；回测从 2018 起。</span>
            <span>· 当前策略分为 6 因子；权重在 2022-2026 上固定，2018-2021 只能算伪样本外。</span>
            <span>· 年化单边换手约 25 倍；扣 10-20bp 成本后年化约 13-16%，未计冲击成本。</span>
            <span>· 容量受持仓 ETF 流动性硬约束（保守估计百万级）；放大规模前必须先加流动性过滤。</span>
          </Space>
        }
      />

      <Card size="small" title="防御因子（策略+防御专用，摘要）">
        <Row gutter={[24, 12]}>
          <Col xs={24} lg={12}>
            <Typography.Title level={5}>先过硬底线</Typography.Title>
            <Typography.Paragraph style={{ marginBottom: 8 }}>
              防御候选不是“名字像防御”就能进，先要求：
            </Typography.Paragraph>
            <Space direction="vertical" size={4}>
              <Typography.Text>· 60 日下跌捕获 &lt; 1：跌的时候要比沪深300 少跌</Typography.Text>
              <Typography.Text>· 60 日 Beta &lt; 1：不能比宽基更敏感</Typography.Text>
              <Typography.Text>· 最新成交额 ≥ 5000 万：要有可交易流动性（当前取最新日，不是 20 日均额）</Typography.Text>
              <Typography.Text>· 决策日收盘 ≥ 自身 MA60：跌破（水下）不入选；评分仍用全池</Typography.Text>
              <Typography.Text>· 排除 QDII/港股/海外/商品/黄金/债券；宽基不按名字排除</Typography.Text>
            </Space>
          </Col>
          <Col xs={24} lg={12}>
            <Typography.Title level={5}>再算防御分</Typography.Title>
            <Typography.Paragraph style={{ marginBottom: 8 }}>
              对通过底线的候选做截面 rank-z，再等权求和：
            </Typography.Paragraph>
            <Typography.Paragraph code style={{ fontSize: 12 }}>
              z(-下跌捕获) + z(下跌超额) + z(-Beta) + z(-60日波动) + z(120日回撤)
            </Typography.Paragraph>
            <Typography.Text type="secondary">
              下跌超额 = 下跌日 ETF 收益 - 沪深300 收益；120日回撤越接近 0 越好。
            </Typography.Text>
          </Col>
        </Row>
        <Typography.Paragraph type="secondary" style={{ marginTop: 12, marginBottom: 0 }}>
          完整筛选链路、相关性去重和当前实时候选见上方「防御 ETF 筛选」标签页；这里只保留摘要。
        </Typography.Paragraph>
      </Card>

      <FactorPanel />
    </Space>
  );
}

/** 因子说明：核心因子、breadth60、防御 ETF 筛选三页。 */
export default function FactorGuide() {
  const [params, setParams] = useSearchParams();
  const raw = params.get('tab');
  const tab = raw === 'breadth60' || raw === 'defense' ? raw : 'factors';
  const defense = useDefenseBasket();

  const setTab = (key: string) => {
    const next = new URLSearchParams(params);
    if (key === 'factors') next.delete('tab');
    else next.set('tab', key);
    setParams(next, { replace: true });
  };

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card size="small">
        <Space direction="vertical" size={4} style={{ width: '100%' }}>
          <Typography.Title level={4} style={{ margin: 0 }}>因子与规则说明</Typography.Title>
          <Typography.Text type="secondary">
            核心因子与换仓规则 · breadth60 市场宽度 · 防御 ETF 筛选
          </Typography.Text>
        </Space>
      </Card>
      <Tabs
        size="small"
        activeKey={tab}
        onChange={setTab}
        items={[
          { key: 'factors', label: '核心因子与系统', children: <CoreFactorContent /> },
          {
            key: 'breadth60',
            label: 'breadth60 市场宽度',
            children: <BreadthGuide data={defense.data} loading={defense.isLoading} error={defense.error} />,
          },
          {
            key: 'defense',
            label: '防御 ETF 筛选',
            children: (
              <DefenseScreeningGuide data={defense.data} loading={defense.isLoading} error={defense.error} />
            ),
          },
        ]}
      />
    </Space>
  );
}
