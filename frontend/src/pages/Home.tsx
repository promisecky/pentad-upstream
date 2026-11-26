import { Alert, Button, Card, Col, Divider, Row, Space, Tag, Typography } from 'antd';
import { Link } from 'react-router-dom';

const { Title, Paragraph, Text } = Typography;

const STRATEGIES = [
  {
    key: 'core',
    title: '原始策略',
    color: 'red',
    rule: '每 5 个交易日，按 6 因子截面分选 top5，节点之间持仓不变。',
    detail: '进攻引擎：动量、位置、份额流、放量和 MACD 穿轴共同排序。',
  },
  {
    key: 'gate',
    title: '年线限制',
    color: 'blue',
    rule: '沪深300 收盘在 MA250 上方才执行原始策略，否则空仓。',
    detail: '风险门控：不预测，只在中长期趋势走弱时降低暴露。',
  },
  {
    key: 'defense',
    title: '防御策略',
    color: 'orange',
    rule: 'breadth60 < 30% 且沪深300 < MA250 时，切到动态防御篮子。',
    detail: '风险层：先过“跌得比宽基少”的底线，再按防御质量排序，40% 权益 + 60% 国债。',
  },
];

export default function Home() {
  // antd Space 默认 inline-flex，margin:auto 对行内级元素不生效；显式改 flex 才能整体居中。
  return (
    <Space
      direction="vertical"
      size={16}
      style={{ display: 'flex', alignItems: 'stretch', width: '100%', maxWidth: 1240, margin: '0 auto' }}
    >
      <Card>
        <Space direction="vertical" size={10} style={{ width: '100%' }}>
          <Space wrap>
            <Title level={2} style={{ margin: 0 }}>
              Pentad
            </Title>
            <Tag color="blue">ETF 日度复盘</Tag>
            <Tag>研究系统</Tag>
            <Tag color="orange">不自动交易</Tag>
          </Space>
          <Paragraph style={{ fontSize: 16, margin: 0 }}>
            用日频数据复盘 A 股 ETF 的横截面轮动：什么时候该进攻、什么时候该空仓、什么时候该切防御。
            目标不是预测每一次波动，而是让策略在风险已经可见时，不要继续满仓高波资产。
          </Paragraph>
          <Alert
            type="warning"
            showIcon
            message="这是研究与复盘工具，不是投资建议，也不执行交易。所有回测收益都不代表未来。"
          />
          <Space wrap>
            <Link to="/macro">
              <Button type="primary">宏观总览</Button>
            </Link>
            <Link to="/strategy/today">
              <Button>进入策略看板</Button>
            </Link>
            <Link to="/factors">
              <Button>查看因子说明</Button>
            </Link>
            <Link to="/etfs">
              <Button type="text">浏览 ETF 清单 →</Button>
            </Link>
          </Space>
        </Space>
      </Card>

      <Row gutter={[16, 16]}>
        {STRATEGIES.map((item) => (
          <Col xs={24} md={8} key={item.key}>
            <Card size="small" title={<Space><Tag color={item.color}>{item.title}</Tag></Space>}>
              <Paragraph strong style={{ minHeight: 66 }}>{item.rule}</Paragraph>
              <Text type="secondary">{item.detail}</Text>
            </Card>
          </Col>
        ))}
      </Row>

      <Card title="为什么这样设计">
        <Row gutter={[24, 16]}>
          <Col xs={24} lg={8}>
            <Title level={5}>为什么是 5 个交易日</Title>
            <Paragraph>
              日频换仓换手和摩擦太高，20 日又太慢。5 个交易日是信号衰减、交易成本与调仓频率的折中；
              节点之间持仓不变，避免每天追涨杀跌。
            </Paragraph>
            <Text type="secondary">对应：每 5 日节点换仓 + 缓冲带 15，跌出前 15 才卖。</Text>
          </Col>
          <Col xs={24} lg={8}>
            <Title level={5}>为什么年线下方空仓</Title>
            <Paragraph>
              沪深300 在 MA250 下方，说明中期趋势已经走弱。年线开关不选股，只做风险门控：
              趋势不好时不执行策略，减少大回撤，而不是追求每年都满仓。
            </Paragraph>
            <Text type="secondary">对应：年线开启 / 关闭 / 对照三条曲线。</Text>
          </Col>
          <Col xs={24} lg={8}>
            <Title level={5}>为什么还需要防御策略</Title>
            <Paragraph>
              年线是慢变量，广度风险可能先出现。当 breadth60 低于 30% 且沪深300 已在 MA250 下方，
              继续持有高波会放大回撤；此时动态筛选抗跌权益，并用国债做风险缓冲。
            </Paragraph>
            <Text type="secondary">防御不是固定名单，而是随市场重新计算。</Text>
          </Col>
        </Row>
        <Divider />
        <Row gutter={[24, 16]}>
          <Col xs={24} lg={12}>
            <Title level={5}>防御策略怎么选</Title>
            <Paragraph>
              先排除“跌得比宽基还多”的标的，再按下跌捕获率、Beta、波动、回撤和相对强度打分；
              每只 ETF 与已选标的的 120 日相关性超过 0.8 就跳过，避免买入一堆同风格资产。
            </Paragraph>
          </Col>
          <Col xs={24} lg={12}>
            <Title level={5}>防御期配置</Title>
            <Paragraph>
              40% 动态防御权益 + 60% 国债。这个比例是 Phase C 回测后的经验折中，不是理论最优；
              如需调整，后端 <Text code>defense.EQUITY_WEIGHT</Text> 有说明，调整后必须重跑回测和验收。
            </Paragraph>
          </Col>
        </Row>
      </Card>

      <Card title="它不做什么">
        <Row gutter={[24, 12]}>
          <Col xs={24} md={8}>
            <Text strong>不预测黑天鹅</Text>
            <Paragraph type="secondary">真正突发的跳空无法靠日频数据提前知道；能做的是风险确认后降暴露。</Paragraph>
          </Col>
          <Col xs={24} md={8}>
            <Text strong>不自动交易</Text>
            <Paragraph type="secondary">页面只做回测、预览和解释，不下单、不接券商。</Paragraph>
          </Col>
          <Col xs={24} md={8}>
            <Text strong>不保证收益</Text>
            <Paragraph type="secondary">历史回测、样本外和防御曲线都是研究证据，不是收益承诺。</Paragraph>
          </Col>
        </Row>
      </Card>

      <Card size="small">
        <Space wrap split={<Divider type="vertical" />}>
          <Link to="/daily">日度复盘</Link>
          <Link to="/factors">因子说明</Link>
          <Link to="/etfs">标的清单</Link>
          <Link to="/jobs">数据任务</Link>
          <Text type="secondary">数据来自本地 SQLite，页面为分析视图。</Text>
        </Space>
      </Card>
    </Space>
  );
}
