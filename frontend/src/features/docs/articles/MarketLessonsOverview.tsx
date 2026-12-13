import { Card, Col, Row, Space, Tag, Typography } from 'antd';
import { ArticleTitle, Section } from './ArticleParts';

const { Paragraph, Text } = Typography;

const LESSONS = [
  {
    key: 'zhizhi',
    tag: '知止（知耻）',
    color: 'red',
    scene: '利润回吐、宏观形态陡变',
    shift: '投资目标与心态',
    action: '从赚钱切换到保本',
  },
  {
    key: 'wukong',
    tag: '勿空（悟空）',
    color: 'orange',
    scene: '熊市亏损、想空仓避险',
    shift: '仓位结构',
    action: '从空仓切换到防御',
  },
  {
    key: 'zhiqin',
    tag: '智勤（智擒）',
    color: 'blue',
    scene: '牛熊反复、长度不可预测',
    shift: '决策方式',
    action: '从预测切换到跟随与调整',
  },
];

export default function MarketLessonsOverview() {
  return (
    <div>
      <ArticleTitle
        title="市场课：知止、勿空、智勤"
        lead="市场不会按教科书走。真正难的不是判断一次牛熊，而是在利润回吐、熊市漫长、反复拉扯时，仍然做出可持续的选择。"
      />

      <Section title="三课分别解决什么">
        <Row gutter={[12, 12]}>
          {LESSONS.map((item) => (
            <Col xs={24} md={8} key={item.key}>
              <Card size="small" style={{ height: '100%' }}>
                <Space direction="vertical" size={6}>
                  <Tag color={item.color}>{item.tag}</Tag>
                  <Text strong>{item.scene}</Text>
                  <Text type="secondary">换的是：{item.shift}</Text>
                  <Text>{item.action}</Text>
                </Space>
              </Card>
            </Col>
          ))}
        </Row>
      </Section>

      <Section title="三课不是三次操作，而是一套顺序">
        <Paragraph>
          <Text strong>知止</Text>先解决目标：现在到底是赚钱，还是保本？
          <Text strong>勿空</Text>再解决仓位：保本不等于空仓，防御仍然是持仓。
          <Text strong>智勤</Text>最后解决过程：不预测牛熊长度，按已经确认的市场形态反复调整。
        </Paragraph>
        <Paragraph>
          目标错了，仓位就会错；仓位错了，过程再勤奋也会变成频繁交易。
          三课的顺序不能反：先定目标，再定仓位，最后才是节奏。
        </Paragraph>
      </Section>

      <Section title="为什么把市场课放在框架之后">
        <Paragraph>
          前两篇讲的是“怎么判断、怎么选股”；这一篇讲的是“判断之后，人怎么不被市场带走”。
          规则可以帮你计算，但不能替你承受回撤；市场课是把规则变成可执行的心态。
        </Paragraph>
        <Paragraph type="secondary" style={{ marginBottom: 0 }}>
          不需要把这三课当成格言。把它们当成三次自检：目标有没有换？仓位是不是空了？过程是不是又在预测？
        </Paragraph>
      </Section>
    </div>
  );
}
