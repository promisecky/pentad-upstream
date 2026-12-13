import { Alert, Space, Table, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { ArticleTitle, Section } from './ArticleParts';

const { Paragraph, Text } = Typography;

type FactorRow = {
  key: string;
  factor: string;
  weight: string;
  direction: string;
  meaning: string;
  why: string;
};

const FACTORS: FactorRow[] = [
  {
    key: 'dd60',
    factor: '60 日回撤',
    weight: '+0.20',
    direction: '回撤越深，排名越高',
    meaning: '当前价相对过去 60 个交易日高点的回撤',
    why: '强势趋势中的回调，通常比追高提供更好的风险收益比',
  },
  {
    key: 'z20',
    factor: '20 日超跌',
    weight: '+0.20',
    direction: '越超跌，排名越高',
    meaning: '20 日收益 / 20 日波动率',
    why: '用波动率标准化，避免高波动标的的跌幅被高估或低估',
  },
  {
    key: 'r250',
    factor: '250 日动量',
    weight: '+0.10',
    direction: '动量越强，排名越高',
    meaning: '过去 250 个交易日的累计收益',
    why: '锚定长期强势，避免只买下跌中的弱资产',
  },
  {
    key: 'flow_z_60',
    factor: '5 日份额拥挤',
    weight: '-0.15',
    direction: '流入越多，排名越低',
    meaning: '5 日份额增长相对过去 60 日分布的 z 值',
    why: '拥挤交易后续收益往往较弱，反向使用',
  },
  {
    key: 'amount_z_60',
    factor: '5 日放量',
    weight: '-0.10',
    direction: '放量越大，排名越低',
    meaning: '5 日成交额相对过去 60 日分布',
    why: '放量可能是情绪过热或出货，反向使用',
  },
  {
    key: 'zero_cross_age',
    factor: 'MACD 穿轴天数',
    weight: '+0.10',
    direction: '距上次穿轴越久，排名越高',
    meaning: '最近 60 根 K 线内最后一次 DIF/DEA 穿轴距今天数',
    why: '奖励已经走了一段且没有再次穿轴的稳定趋势，不奖励刚金叉的噪音',
  },
];

const columns: ColumnsType<FactorRow> = [
  { title: '因子', dataIndex: 'factor', width: 120 },
  { title: '权重', dataIndex: 'weight', width: 64 },
  { title: '方向', dataIndex: 'direction', width: 160 },
  { title: '含义', dataIndex: 'meaning', width: 210 },
  { title: '为什么', dataIndex: 'why' },
];

export default function AttackFactors() {
  return (
    <div>
      <ArticleTitle
        title="进攻策略因子：在强势趋势里买回调"
        lead="进攻策略不是追当天涨得最多的，而是用 6 个因子在同一时点给全市场 ETF 排序：长期趋势要强，短期要超跌，同时避开拥挤和放量。"
      />

      <Section title="1. 先过滤，再评分">
        <Space direction="vertical" size={6} style={{ marginBottom: 12 }}>
          <Text>· 候选池：指数型-股票 ETF，且属于 A 股权益；排除 QDII、港股、海外、商品、债券。</Text>
          <Text>· 至少 62 根 K 线，有份额数据，最新规模 ≥ 2 亿元。</Text>
          <Text>· 份额严格 T-1：排名和目标只使用信号日之前最后一个份额日期，避免未来函数。</Text>
          <Text>· 当日截面少于 20 只时，所有因子记中性 0，不产生有效排序。</Text>
        </Space>
        <Paragraph>
          每个因子先转成<Text strong>当日截面排名分</Text>：把全市场候选按该因子排序，压到大约 -1 到 +1。
          这样做的好处是不受极端值影响，不同量纲的因子也能直接相加。分数是<Text strong>相对排序</Text>，
          不是预测收益。
        </Paragraph>
      </Section>

      <Section title="2. 六个因子">
        <Table<FactorRow>
          size="small"
          rowKey="key"
          columns={columns}
          dataSource={FACTORS}
          pagination={false}
          scroll={{ x: 820 }}
        />
        <Space direction="vertical" size={8} style={{ marginTop: 12 }}>
          <Paragraph style={{ margin: 0 }}>
            <Text strong>60 日回撤 + 20 日超跌</Text>：这是“买回调”的核心。回撤看价格离近期高点有多远，
            超跌则用波动率做标准化；同样是跌 5%，低波动标的可能比高波动标的更“超跌”。两者一起，
            避免只因为跌得多就买入一只本来就很波的资产。
          </Paragraph>
          <Paragraph style={{ margin: 0 }}>
            <Text strong>250 日动量</Text>：这是“趋势锚”。没有它，策略会变成单纯抄底；
            有了它，策略更偏向“长期强势的标的，短期回调”。权重只有 0.10，不会压过回调和超跌。
          </Paragraph>
          <Paragraph style={{ margin: 0 }}>
            <Text strong>5 日份额拥挤 + 5 日放量</Text>：这两个因子是反向的。份额短期流入越多、成交额放得越大，
            说明交易越拥挤、情绪越热，后续收益反而可能更弱。它们用来避免在情绪高点追进去。
          </Paragraph>
          <Paragraph style={{ margin: 0 }}>
            <Text strong>MACD 穿轴天数</Text>：它不奖励“刚金叉”，而是奖励“穿轴之后已经走了一段、
            趋势没有再次被打断”的标的。距离上次穿轴越久，排名越高；刚穿轴的标的不占优。
          </Paragraph>
          <Paragraph type="secondary" style={{ margin: 0 }}>
            六个权重之和不是 1（约为 0.35），绝对数值不重要；排序只看相对大小。
          </Paragraph>
        </Space>
      </Section>

      <Section title="3. 评分怎么变成持仓">
        <Space direction="vertical" size={6}>
          <Text>· 按总分从高到低排序，取前 5 只，等权持有。</Text>
          <Text>
            · 缓冲带：已持有的标的只要仍在第 15 名以内，就继续持有；空位再按同一份排名补足。
            这样不会因为从第 4 名滑到第 6 名就立刻卖出。
          </Text>
          <Text>· 调仓：每 5 个交易日一个固定节点，从 2015-01-05 起锚定；节点之间持仓不变。</Text>
          <Text>· 时点：节点日收盘同时完成卖出和买入；排名使用 T-1 份额，不使用当天尚未发布的份额。</Text>
        </Space>
      </Section>

      <Section title="4. 附加扣分：高位高波">
        <Alert
          type="warning"
          showIcon
          message="这不是第七个因子，而是尾部风险保险"
          description="当 20 日年化波动 ≥ 45%，且收盘价距 250 日高点不超过 3% 时，总分再减 0.10。它只减不加，用来避免在极端高位追逐高波资产；条件不满足时不扣分。"
        />
      </Section>

      <Section title="5. 边界">
        <Space direction="vertical" size={6}>
          <Text>· 横截面排序不是择时信号；如果全市场一起下跌，前 5 名也可能亏钱。</Text>
          <Text>· 因子权重和方向来自研究，调整必须重新回测；不要凭近期表现随意改。</Text>
          <Text>· 2015–2017 年候选池样本偏少，排序区分度不足；正式评估应更看重 2018 年之后。</Text>
          <Text>· 策略只使用信号日及之前的价格、成交额和 T-1 份额，不引用未来数据。</Text>
          <Text>· 这是研究与复盘工具，不构成投资建议，也不自动交易。</Text>
        </Space>
      </Section>
    </div>
  );
}
