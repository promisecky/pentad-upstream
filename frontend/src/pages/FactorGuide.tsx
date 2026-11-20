import { Alert, Card, Col, Row, Space, Statistic, Steps, Tag, Typography } from 'antd';
import FactorPanel from '../components/daily/FactorPanel';

const PIPELINE = [
  { title: '取数', description: '只读 ≤ 信号日 T 的日K、份额与指数' },
  { title: '漏斗', description: '指数型股票 → A股 → ≥62根K线 → 有份额 → 规模≥2亿' },
  { title: '评分', description: '启用因子当日截面 rank_z 加权求和' },
  { title: '换仓', description: '每 5 个交易日一个节点；前 15 名内继续持有' },
  { title: '结算', description: '周四收盘卖、周五开盘买卖，日度按 T+1 收盘跟踪' },
];

export default function FactorGuide() {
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
          ['T-1', '份额口径', '节点日收盘只有前一日份额'],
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
            节点日 T：先用 <Tag>T-1 份额</Tag> 算一版预备排名，决定周四收盘先卖谁；T+1 份额落地后按完整排名重新算目标，
            周五开盘补买、顺延卖出。持仓在节点之间不变，日度记录只是逐日跟踪这批持仓的 T+1 收益。
          </Typography.Text>
          <Typography.Text type="secondary">
            已持有名字只要仍在预备排名前 15，就继续留在缓冲带；空位按当日排名补足。缓冲带是为了降低换手，不是每天追最强 5 只。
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

      <FactorPanel />
    </Space>
  );
}
