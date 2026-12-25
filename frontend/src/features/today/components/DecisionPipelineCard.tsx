import { Card, Col, Row, Space, Tag, Typography } from 'antd';
import { Link } from 'react-router-dom';
import { DOCS_PATH } from '@/app/routes';
import type { TodayCalendar, TodayMacroSection, TodayStatus, TodayStrategySection } from '@/api/types';

const { Text } = Typography;

interface LaneStep {
  no: string;
  cond: string;
  action: string;
  reasons: string[];
}

const ATTACK_STEPS: LaneStep[] = [
  { no: '①', cond: '判熊？', action: '⚡ 当天切防御（不看日历）', reasons: ['defense_enter'] },
  { no: '②', cond: '换仓日 i%6==4？', action: '🔁 换票：重选 TOP5', reasons: ['attack_rotate'] },
  { no: '③', cond: '拆分 T+1 打到持仓？', action: '⚠️ 插队强换', reasons: ['split_clean'] },
  { no: '④', cond: '以上都不是', action: '💤 睡觉（持仓漂移）', reasons: ['attack_hold'] },
];

const DEFENSE_STEPS: LaneStep[] = [
  {
    no: '①',
    cond: '判熊？→ 换仓日再平衡，否则睡觉',
    action: '🛡️ 守',
    reasons: ['defense_rebalance', 'defense_hold'],
  },
  { no: '②', cond: '非熊 且 偶数日？', action: '🏃 切进攻', reasons: ['defense_exit'] },
  { no: '③', cond: '非熊 但 奇数日', action: '💤 睡觉（等偶数日）', reasons: ['defense_hold_bull'] },
];

const CASH_STEPS: LaneStep[] = [
  { no: '①', cond: '偶数日？', action: '🏗️ 建仓（按牛熊进攻/防）', reasons: ['initial_buy'] },
  { no: '②', cond: '奇数日', action: '💤 持币等待', reasons: ['initial_hold', 'bear_cash_hold'] },
];

const STATE_LABEL: Record<string, { label: string; color: string }> = {
  attack: { label: '进攻', color: 'red' },
  defense: { label: '防御', color: 'orange' },
  cash: { label: '现金', color: 'default' },
};

function fmtPct(value: number | null | undefined): string {
  return value == null || !Number.isFinite(value) ? '—' : `${(value * 100).toFixed(1)}%`;
}

function shortName(name: string | null, code: string): string {
  const base = (name ?? code).replace(/(ETF|联接|发起式)/g, '').trim();
  return base.length > 7 ? `${base.slice(0, 7)}…` : base || code;
}

/** 最近换仓事实日志：哪个节点换的、当时牛熊、状态转移、进出标的。 */
function RecentRebalances({ items }: { items: NonNullable<TodayCalendar['recent_rebalances']> }) {
  if (!items.length) {
    return (
      <Text type="secondary" style={{ fontSize: 12 }}>
        窗口内暂无换仓记录。
      </Text>
    );
  }
  return (
    <Space direction="vertical" size={8} style={{ width: '100%' }}>
      {items.map((item) => {
        const switched = item.state_before && item.state && item.state_before !== item.state;
        return (
          <div
            key={item.date}
            style={{
              padding: '6px 8px',
              borderRadius: 8,
              border: '1px solid var(--pentad-border, #2a3442)',
              background: 'var(--pentad-table-head, rgba(255,255,255,0.02))',
            }}
          >
            <Space wrap size={5}>
              <Text style={{ fontSize: 12, fontVariantNumeric: 'tabular-nums' }}>{item.date.slice(5)}</Text>
              <Tag
                color={item.regime === 'bear' ? 'green' : 'red'}
                style={{ marginInlineEnd: 0, fontSize: 11, lineHeight: '17px', padding: '0 5px' }}
              >
                {item.regime === 'bear' ? '熊' : '牛'}
              </Tag>
              {switched ? (
                <Tag color="gold" style={{ marginInlineEnd: 0, fontSize: 11, lineHeight: '17px', padding: '0 5px' }}>
                  {STATE_LABEL[item.state_before ?? '']?.label ?? item.state_before}→
                  {STATE_LABEL[item.state ?? '']?.label ?? item.state}
                </Tag>
              ) : null}
              <Text strong style={{ fontSize: 12 }}>
                {item.reason_text}
              </Text>
            </Space>
            {(item.added.length > 0 || item.removed.length > 0) && (
              <div style={{ marginTop: 3, fontSize: 11.5, lineHeight: '18px' }}>
                {item.added.map((code) => (
                  <span
                    key={`a-${code.code}`}
                    title={`${code.name ?? code.code} ${code.code} 新买入`}
                    style={{ color: 'var(--pentad-up, #cf1322)', marginInlineEnd: 8 }}
                  >
                    +{shortName(code.name, code.code)}
                  </span>
                ))}
                {item.removed.map((code) => (
                  <span
                    key={`r-${code.code}`}
                    title={`${code.name ?? code.code} ${code.code} 清仓卖出`}
                    style={{ color: 'var(--pentad-down, #389e0d)', marginInlineEnd: 8 }}
                  >
                    -{shortName(code.name, code.code)}
                  </span>
                ))}
              </div>
            )}
          </div>
        );
      })}
    </Space>
  );
}

/** 今日决策流水线卡：左侧走当前状态的决策步骤，右侧列最近换仓事实，底部今日观察项。 */
export default function DecisionPipelineCard({
  strategy,
  macro,
  calendar,
  status,
}: {
  strategy?: TodayStrategySection;
  macro?: TodayMacroSection;
  calendar?: TodayCalendar;
  status?: TodayStatus;
  loading?: boolean;
  error?: unknown;
}) {
  const src = strategy?.data;
  if (!src) return null;
  const state = src.state_before ?? src.state ?? 'cash';
  const regime = src.regime ?? null;
  const reason = src.reason ?? null;
  const macroData = macro?.data;
  // 危险象限：盘中优先用 preview 透传，正式/旧快照回退宏观 section 字段
  const risk = src.macro_risk_condition ?? macroData?.risk_condition ?? null;
  const up10 = macroData?.up_ratio_ma10 ?? null;
  const line = state === 'defense' ? 30 : 35;
  const isDue = Boolean(calendar?.is_rebalance_day);
  const isEntry = Boolean(calendar?.is_entry_day);

  const steps = state === 'attack' ? ATTACK_STEPS : state === 'defense' ? DEFENSE_STEPS : CASH_STEPS;
  const firedIndex = steps.findIndex((step) => reason && step.reasons.includes(reason));

  let translateTag: { text: string; color: string } | null = null;
  if (regime === 'bear') translateTag = { text: '判熊', color: 'green' };
  else if (risk === true) translateTag = { text: '恐慌出清', color: 'default' };
  else if (risk === false) translateTag = { text: '安全区', color: 'red' };

  const dueNote = isDue
    ? '今天 ✓'
    : calendar?.trading_days_to_rebalance != null
      ? `下次还有 ${calendar.trading_days_to_rebalance} 个交易日`
      : calendar?.next_rebalance_date
        ? `下次 ${calendar.next_rebalance_date}`
        : '—';
  const entryNote = isEntry
    ? '今天 ✓'
    : calendar?.next_entry_date
      ? `下次 ${calendar.next_entry_date}`
      : '非偶数日';

  return (
    <Card
      size="small"
      title={
        <Space wrap size={6}>
          <span>今日决策流水线</span>
          <Tag color={STATE_LABEL[state]?.color} style={{ marginInlineEnd: 0 }}>
            持仓：{STATE_LABEL[state]?.label ?? state}
          </Tag>
          {translateTag ? (
            <Tag color={translateTag.color} style={{ marginInlineEnd: 0 }}>
              {translateTag.text}
            </Tag>
          ) : null}
          <Tag style={{ marginInlineEnd: 0 }}>换仓日 {dueNote}</Tag>
          <Tag style={{ marginInlineEnd: 0 }}>偶数日 {entryNote}</Tag>
        </Space>
      }
    >
      <Space direction="vertical" size={10} style={{ width: '100%' }}>
        <Text type="secondary" style={{ fontSize: 12.5 }}>
          判熊 = 危险象限{risk == null ? '' : risk ? ' ✓' : ' ✗'} 且 up10 &gt; 本侧线；
          up10 <Text strong>{fmtPct(up10)}</Text> vs {state === 'defense' ? '防御' : '进攻'}线{' '}
          <Text strong>{line}%</Text>
          {up10 != null && risk === true && (
            <Text type="secondary">
              {' '}
              （另一侧线 {line === 30 ? '35' : '30'}% 会判
              {up10 * 100 > (line === 30 ? 35 : 30) ? '熊' : '非熊'}——滞回灰区即两侧不同判）
            </Text>
          )}
        </Text>
        <Row gutter={[12, 12]}>
          <Col xs={24} md={13}>
            <Space direction="vertical" size={6} style={{ width: '100%' }}>
              {steps.map((step, index) => {
                const fired = index === firedIndex;
                const passed = firedIndex >= 0 && index < firedIndex;
                return (
                  <div
                    key={step.no}
                    style={{
                      display: 'flex',
                      gap: 8,
                      alignItems: 'baseline',
                      padding: '6px 8px',
                      borderRadius: 8,
                      border: fired ? '1px solid var(--pentad-up)' : '1px solid transparent',
                      background: fired ? 'rgba(207,19,34,0.07)' : 'transparent',
                      opacity: !fired && firedIndex >= 0 ? 0.55 : 1,
                    }}
                  >
                    <Text style={{ fontWeight: 700, minWidth: 16 }}>{step.no}</Text>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        {step.cond}
                      </Text>
                      <div>
                        <Text strong style={{ fontSize: 12.5, color: fired ? 'var(--pentad-up)' : undefined }}>
                          {step.action}
                        </Text>
                      </div>
                    </div>
                    <span style={{ whiteSpace: 'nowrap' }}>
                      {fired ? (
                        <Tag color="red" style={{ marginInlineEnd: 0 }}>
                          命中
                        </Tag>
                      ) : passed ? (
                        <Text type="secondary" style={{ fontSize: 11 }}>
                          未命中
                        </Text>
                      ) : (
                        <Text type="secondary" style={{ fontSize: 11 }}>
                          未走到
                        </Text>
                      )}
                    </span>
                  </div>
                );
              })}
            </Space>
          </Col>
          <Col xs={24} md={11}>
            <Text
              type="secondary"
              style={{ fontSize: 12, display: 'block', marginBottom: 6, letterSpacing: 0.5 }}
            >
              最近换仓 · 事实
            </Text>
            <RecentRebalances items={calendar?.recent_rebalances ?? []} />
            <Text type="secondary" style={{ fontSize: 11, display: 'block', marginTop: 6 }}>
              网格外换仓（转熊当日、转攻偶数日、拆分插队）同样在此列出；完整账本见记录页。
            </Text>
          </Col>
        </Row>
        <Space wrap size={6}>
          {up10 != null && risk === true && regime === 'bear' ? (
            <Tag color="green" style={{ marginInlineEnd: 0 }}>
              熊已确认：up10 高于本侧线 {(up10 * 100 - line).toFixed(1)}pp
            </Tag>
          ) : null}
          {up10 != null && risk === true && regime !== 'bear' ? (
            <Tag style={{ marginInlineEnd: 0 }}>
              出清生效：up10 需再升 {(line - up10 * 100).toFixed(1)}pp 才回到本侧线上方
            </Tag>
          ) : null}
          {risk === false ? (
            <Tag color="red" style={{ marginInlineEnd: 0 }}>
              安全区：转熊需先进入危险象限
            </Tag>
          ) : null}
          {src.split_trigger === true ? (
            (src.split_hit_codes ?? []).length > 0 ? (
              <Tag color="orange" style={{ marginInlineEnd: 0 }}>
                ⚠️ 拆分 T+1 命中持仓：{(src.split_hit_codes ?? []).join('、')}
              </Tag>
            ) : (
              <Tag style={{ marginInlineEnd: 0 }}>拆分 T+1 有事件但未命中持仓</Tag>
            )
          ) : src.split_trigger === false ? (
            <Tag style={{ marginInlineEnd: 0 }}>今日无拆分插队</Tag>
          ) : null}
          <Tag style={{ marginInlineEnd: 0 }}>
            {state === 'attack'
              ? '进攻盯 🔁 轮动日；例外：转熊当日 / 拆分插队'
              : state === 'defense'
                ? '防御盯 ⏳ 偶数日（转攻门）+ 🔁 再平衡'
                : '现金盯 ⏳ 偶数日建仓'}
          </Tag>
        </Space>
        <Text type="secondary" style={{ fontSize: 12 }}>
          今日动作：
          <Text strong style={{ fontSize: 12 }}>
            {src.reason_text ?? reason ?? '—'}
          </Text>
          {src.is_rebalance ? (
            <Tag color="gold" style={{ marginInlineStart: 6, marginInlineEnd: 0 }}>
              换仓
            </Tag>
          ) : (
            <Tag style={{ marginInlineStart: 6, marginInlineEnd: 0 }}>不动</Tag>
          )}
          {status?.mode === 'intraday' ? '（盘中模拟，以收盘结算为准）' : ''}
          {'　'}
          <Link to={`${DOCS_PATH}/decision-pipeline`} style={{ fontSize: 12 }}>
            流水线规则说明 →
          </Link>
        </Text>
      </Space>
    </Card>
  );
}
