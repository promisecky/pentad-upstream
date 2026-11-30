import { Card, Col, Row, Space, Statistic, Tag, Typography } from 'antd';
import type { StrategyOverview } from '../../api/types';
import { fmtPct, fmtNum } from '../common/format';

/** 今日宏观状态条：只放事实，不再把策略切换控件混进来。 */
export default function MacroBar({ overview }: { overview: StrategyOverview }) {
  const macro = overview.macro;
  const risk = Boolean(macro?.risk_condition);
  const below = Boolean(macro?.hs300_below_ma250);
  const threshold = macro?.breadth_threshold ?? 0.3;

  return (
    <Card size="small">
      <Row gutter={[16, 12]} align="middle">
        <Col xs={24} md={6}>
          <Typography.Text type="secondary">数据日</Typography.Text>
          <div style={{ fontSize: 22, fontWeight: 600, lineHeight: 1.3 }}>{overview.as_of ?? '—'}</div>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            最近节点 {overview.latest_node ?? '—'} · 下一节点 {overview.next_node ?? '—'}
          </Typography.Text>
        </Col>
        <Col xs={12} md={5}>
          <Statistic
            title="breadth60"
            value={macro?.breadth60 == null ? '—' : fmtPct(macro.breadth60, 1)}
            valueStyle={{ color: risk ? 'var(--pentad-up)' : 'var(--pentad-down)', fontSize: 24 }}
          />
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            阈值 {fmtPct(threshold, 1)}
          </Typography.Text>
        </Col>
        <Col xs={12} md={5}>
          <Statistic
            title="沪深300 / MA250"
            value={macro == null ? '—' : below ? '下方' : '上方'}
            valueStyle={{ color: below ? 'var(--pentad-up)' : 'var(--pentad-down)', fontSize: 24 }}
          />
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {macro?.hs300_close == null ? '—' : `${fmtNum(macro.hs300_close, 2)} / ${fmtNum(macro.hs300_ma250, 2)}`}
          </Typography.Text>
        </Col>
        <Col xs={24} md={8}>
          <Space size={8} wrap>
            <Tag color={risk ? 'red' : 'green'} style={{ fontSize: 14, padding: '2px 10px' }}>
              {risk ? '防御条件成立' : '防御条件不成立'}
            </Tag>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              breadth60 &lt; 30% 且沪深300 在 MA250 下方
            </Typography.Text>
          </Space>
          <Typography.Text type="secondary" style={{ display: 'block', fontSize: 12, marginTop: 6 }}>
            宏观是“今天”的状态；策略状态是“最近节点”的决策，两者日期不同，页面分别标注。
          </Typography.Text>
        </Col>
      </Row>
    </Card>
  );
}
