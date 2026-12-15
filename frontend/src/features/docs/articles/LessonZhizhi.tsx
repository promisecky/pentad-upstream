import { Alert, Space, Typography } from 'antd';
import MarketLessonChart from '../components/MarketLessonChart';
import { ArticleTitle, Section } from './ArticleParts';

const { Paragraph, Text } = Typography;

export default function LessonZhizhi() {
  return (
    <div>
      <ArticleTitle
        title="知止（知耻）：利润回吐时，先把目标换掉"
        lead="利润回吐时，最危险的不是回撤本身，而是“必须把亏掉的钱赚回来”的执念。知止，是在宏观形态陡变时，把投资目标从赚钱切换成保本；知耻，是承认浮盈不是到手的钱，也承认自己无法预测。"
      />
      <MarketLessonChart windowKey="2026" />

      <Section title="1. 参照点决定下一步">
        <Paragraph>
          先看一组很直观的数字：120 万跌到 100 万。同样是 100 万，
          拿 120 万记账，它是“亏了 20 万”，人会本能地加风险、等回本；
          拿 100 万当新起点，问题只剩一句——如果今天是空仓，我还会买成现在这样吗？
        </Paragraph>
        <Paragraph>
          参照点不是会计细节，它直接决定下一步动作。盯着最高点，你会把防御当成失败，把反弹当成回本机会；
          盯着今天收盘，你才有机会问：以现在的市场形态，什么仓位是合理的？
        </Paragraph>
        <Alert
          type="warning"
          showIcon
          message="防御不承诺把 120 万赚回来"
          description="它只承诺让你还留在场上。回本的算术站在新起点这边：−10% 要 +11%，−20% 要 +25%，−30% 要 +43%，−50% 要 +100%。亏损越深，回本越贵；而“回本”本身就是把参照点锁在高点的说法。"
        />
      </Section>

      <Section title="2. 宏观形态陡变，目标也要变">
        <Paragraph>
          当 breadth60 低于 30%、沪深300 在 MA250 下方，且 10 日均上涨 ETF 占比仍高于 35% 时，
          熊市成立并转入防御；已在防御中时，只有该占比降到 30% 及以下或危险解除，才考虑退出。
          这时候市场已经不是在问“谁涨得更多”，而是在问“谁能少亏”。
          如果还拿“今年要赚多少”的目标要求自己，就会把防御当成失败，把每一次反弹都当成必须抓住的机会。
        </Paragraph>
        <Paragraph>
          知止的核心不是看空，而是切换目标：从“赚更多”切换到“守住本金”，
          从“收益目标”切换到“回撤预算”。目标换了，防御才不是认输，而是执行。
        </Paragraph>
      </Section>

      <Section title="3. 知耻：承认浮盈不是到手的钱">
        <Paragraph>
          知耻不是自责，也不是骂自己看错；知耻是不自欺。
          浮盈不是已经到手的钱，市场不欠你一个回本，过去的判断也不能成为继续冒险的理由。
        </Paragraph>
        <Space direction="vertical" size={6}>
          <Text>· 不用“再等等”代替规则：等来的往往不是回本，而是更深的回撤。</Text>
          <Text>· 不在破位后摊低成本：摊低的是成本，放大的是风险。</Text>
          <Text>· 不把反弹当成证明自己没错：反弹是市场给的，不是判断正确的奖赏。</Text>
        </Space>
      </Section>

      <Section title="4. 具体动作">
        <Space direction="vertical" size={6}>
          <Text>· 把参照点从“最高点”换成“今天收盘”。</Text>
          <Text>· 先问目标：现在是赚钱，还是保本？目标不同，仓位不同。</Text>
          <Text>· 接受防御的机会成本：反弹时可能跑输，但回撤更浅，才有下一次参与的资格。</Text>
          <Text>· 按确认后的市场形态切换，不按盘中情绪切换。</Text>
        </Space>
      </Section>

      <Section title="5. 自检">
        <Space direction="vertical" size={6}>
          <Text>· 我现在的目标，是赚钱还是保本？</Text>
          <Text>· 如果今天空仓，我还会买成现在这样吗？</Text>
          <Text>· 我是在等回本，还是在等市场重新确认？</Text>
        </Space>
      </Section>
    </div>
  );
}
