import { Alert, Card, Col, Progress, Row, Space, Statistic, Tag, Typography } from 'antd';
import type { DefenseBasket } from '../../api/types';
import { fmtPct } from '../common/format';

function Snapshot({ data, loading, error }: { data?: DefenseBasket; loading: boolean; error: unknown }) {
  if (error) {
    return <Alert type="error" showIcon message="当前宏观快照加载失败" description={String(error)} />;
  }
  if (loading || !data) {
    return <Card size="small" loading />;
  }
  const breadth = data.breadth60;
  const threshold = data.threshold;
  const below = breadth != null && breadth < threshold;
  return (
    <Space direction="vertical" size={8} style={{ width: '100%' }}>
      <Row gutter={[16, 16]}>
        <Col xs={12} md={6}>
          <Statistic title="当前 breadth60" value={breadth == null ? '—' : fmtPct(breadth, 2)} />
        </Col>
        <Col xs={12} md={6}>
          <Statistic title="防御阈值" value={fmtPct(threshold, 0)} />
        </Col>
        <Col xs={12} md={6}>
          <Statistic title="沪深300 / MA250" value={data.hs300_below_ma250 ? '年线下方' : '年线上方'} />
        </Col>
        <Col xs={12} md={6}>
          <Statistic title="防御条件" value={data.risk ? '成立' : '不成立'} valueStyle={{ color: data.risk ? 'var(--pentad-up)' : 'var(--pentad-down)' }} />
        </Col>
      </Row>
      <Progress
        percent={breadth == null ? 0 : Math.max(0, Math.min(100, breadth * 100))}
        showInfo={false}
        strokeColor={below ? 'var(--pentad-up)' : 'var(--pentad-down)'}
        trailColor="var(--pentad-border)"
      />
      <Space size={6} wrap>
        <Tag color={below ? 'red' : 'green'}>{below ? '低于 30% 阈值' : '高于 30% 阈值'}</Tag>
        <Tag color={data.hs300_below_ma250 ? 'red' : 'green'}>
          {data.hs300_below_ma250 ? '沪深300 在 MA250 下方' : '沪深300 在 MA250 上方'}
        </Tag>
        <Tag color={data.risk ? 'volcano' : 'default'}>{data.risk ? '防御条件成立' : '防御条件未成立'}</Tag>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>指标日 {data.as_of ?? '—'}</Typography.Text>
      </Space>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        防御不是只看 breadth60；必须同时满足 breadth60 &lt; 30% 和沪深300 &lt; MA250。
      </Typography.Text>
    </Space>
  );
}

/** breadth60 独立说明页：定义、口径、读法与边界。 */
export default function BreadthGuide({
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
      <Card size="small" title="breadth60 是什么">
        <Space direction="vertical" size={8} style={{ width: '100%' }}>
          <Typography.Paragraph style={{ marginBottom: 0 }}>
            breadth60 是本项目自己的 <Typography.Text strong>ETF 市场宽度指标</Typography.Text>：
            在境内 A 股权益 ETF 池中，有多少比例的 ETF 当前收盘价高于自己的 60 个交易日简单移动平均线（MA60）。
          </Typography.Paragraph>
          <Typography.Paragraph code style={{ marginBottom: 0 }}>
            breadth60 = 收盘价 &gt; 自己的 MA60 的 ETF 数量 ÷ 有完整 60 日历史的 ETF 数量
          </Typography.Paragraph>
          <Typography.Text type="secondary">
            它不是“今天多少股票上涨”，也不是沪深300成分股的宽度；它是 ETF 池的中期趋势参与度。
          </Typography.Text>
        </Space>
      </Card>

      <Card size="small" title="当前快照">
        <Snapshot data={data} loading={loading} error={error} />
      </Card>

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={12}>
          <Card size="small" title="统计对象">
            <Space direction="vertical" size={4}>
              <Typography.Text>· fund_type = 指数型-股票 的 ETF。</Typography.Text>
              <Typography.Text>· 排除港股/海外/QDII、纳斯达克/标普/恒生/日经、黄金、国债等。</Typography.Text>
              <Typography.Text>· 每只 ETF 等权计数，不按规模加权。</Typography.Text>
              <Typography.Text>· 没有 60 个交易日历史的 ETF 不进入分母。</Typography.Text>
              <Typography.Text type="secondary">因此它是“ETF 宽度代理”，不是全 A 股官方市场宽度。</Typography.Text>
            </Space>
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card size="small" title="和「上涨占比」的区别">
            <Space direction="vertical" size={4}>
              <Typography.Text><Typography.Text strong>上涨占比</Typography.Text>：单日尺度，最近结算日多少 ETF 当天上涨。</Typography.Text>
              <Typography.Text><Typography.Text strong>breadth60</Typography.Text>：约三个月尺度，多少 ETF 仍在 MA60 上方。</Typography.Text>
              <Typography.Text type="secondary">
                今天上涨占比 8%，breadth60 仍可能接近 10%；前者是“今天冷不冷”，后者是“过去三个月趋势坏没坏”。
              </Typography.Text>
            </Space>
          </Card>
        </Col>
      </Row>

      <Card size="small" title="怎么读">
        <Space direction="vertical" size={4}>
          <Typography.Text><Tag color="green">&gt; 80%</Tag> 广泛上涨，趋势参与度很高。</Typography.Text>
          <Typography.Text><Tag color="green">60–80%</Tag> 多数 ETF 在 MA60 上方，趋势偏强。</Typography.Text>
          <Typography.Text><Tag color="blue">40–60%</Tag> 分化、轮动。</Typography.Text>
          <Typography.Text><Tag color="orange">30–40%</Tag> 偏弱，但还没到防御阈值。</Typography.Text>
          <Typography.Text><Tag color="red">&lt; 30%</Tag> 广泛跌破季度均线，内部明显走弱。</Typography.Text>
          <Typography.Text><Tag color="volcano">&lt; 10%</Tag> 极端弱势，绝大多数 ETF 都在 MA60 下方。</Typography.Text>
        </Space>
        <Typography.Paragraph type="secondary" style={{ marginTop: 8, marginBottom: 0 }}>
          低 breadth 可以持续很久，它是风险确认指标，不是“超卖反弹”或抄底信号。
        </Typography.Paragraph>
      </Card>

      <Card size="small" title="为什么是 60 日、30%">
        <Space direction="vertical" size={6}>
          <Typography.Text>
            <Typography.Text strong>60 个交易日</Typography.Text>约一个季度：比 5/20 日更平滑，不容易被一两天反弹骗；
            比 250 日更敏感，能更早看到市场内部恶化。代价是滞后——它不会在下跌第一天报警。
          </Typography.Text>
          <Typography.Text>
            <Typography.Text strong>30%</Typography.Text>表示“绝大多数 ETF 已跌破季度均线”，属于比较明确的广泛弱势；
            50% 附近只是涨跌参半。30% 是策略参数（BREADTH_THRESHOLD），不是市场公认定律，修改必须重新回测。
          </Typography.Text>
        </Space>
      </Card>

      <Card size="small" title="容易误解的地方">
        <Space direction="vertical" size={4}>
          <Typography.Text>· 不是“90% 的股票今天下跌”，而是“约 90% 的 ETF 低于自己的 MA60”。</Typography.Text>
          <Typography.Text>· 不是沪深300成分股宽度，也不是全 A 股宽度；同一指数可能有很多只重复 ETF。</Typography.Text>
          <Typography.Text>· 不是估值指标，低 breadth 不代表“便宜”；它可以继续更低。</Typography.Text>
          <Typography.Text>· 有滞后性；MA60 是过去 60 日均价，优势是稳定，不是抢反弹。</Typography.Text>
          <Typography.Text>· 新 ETF 上市、同指数多只产品、主题 ETF 密集发行，都会改变分母和结构权重。</Typography.Text>
        </Space>
      </Card>

      <Card size="small" title="口径来源">
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          计算：ops/analytics_backfill.py → _equity_codes() / rebuild_macro()；
          口径参数：domain/contracts.py → BREADTH_THRESHOLD = 0.30；
          唯一事实源：fact_macro_daily.breadth60。前端只读，不自行重算。
        </Typography.Text>
      </Card>
    </Space>
  );
}
