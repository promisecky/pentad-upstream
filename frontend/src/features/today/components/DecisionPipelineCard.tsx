import { useMemo, useState } from 'react';
import { Button, Card, Col, Row, Space, Tag, Typography } from 'antd';
import { LeftOutlined, RightOutlined } from '@ant-design/icons';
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

const WEEK_HEADERS = ['一', '二', '三', '四', '五', '六', '日'];

function fmtPct(value: number | null | undefined): string {
  return value == null || !Number.isFinite(value) ? '—' : `${(value * 100).toFixed(1)}%`;
}

function pad2(value: number): string {
  return `${value}`.padStart(2, '0');
}

/** 月历节奏组件：轮动日 🔁、偶数日 ●、今天蓝框、上次实际换仓金底“换”。 */
function MonthRhythmCalendar({
  gridDays,
  today,
  rebalanceHistory,
  todayRebalanced,
}: {
  gridDays: NonNullable<TodayCalendar['grid_days']>;
  today: string;
  rebalanceHistory: NonNullable<TodayCalendar['rebalance_history']>;
  todayRebalanced: boolean;
}) {
  const [viewMonth, setViewMonth] = useState(today.slice(0, 7));
  const flags = useMemo(() => {
    const map = new Map<string, { is_rebalance: boolean; is_entry: boolean }>();
    for (const item of gridDays) map.set(item.date, item);
    return map;
  }, [gridDays]);
  const history = useMemo(() => {
    const map = new Map<string, { reason: string; reason_text: string }>();
    for (const item of rebalanceHistory) map.set(item.date, item);
    return map;
  }, [rebalanceHistory]);
  const months = useMemo(() => {
    const set = new Set<string>();
    for (const item of gridDays) set.add(item.date.slice(0, 7));
    return [...set].sort();
  }, [gridDays]);

  const [year, month] = viewMonth.split('-').map(Number);
  const daysInMonth = new Date(year, month, 0).getDate();
  const leading = (new Date(year, month - 1, 1).getDay() + 6) % 7; // 周一起
  const cells: Array<{ date: string | null; day: number }> = [];
  for (let i = 0; i < leading; i += 1) cells.push({ date: null, day: 0 });
  for (let d = 1; d <= daysInMonth; d += 1) {
    cells.push({ date: `${year}-${pad2(month)}-${pad2(d)}`, day: d });
  }
  const monthIndex = months.indexOf(viewMonth);

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6 }}>
        <Button
          size="small"
          type="text"
          icon={<LeftOutlined />}
          disabled={monthIndex <= 0}
          onClick={() => setViewMonth(months[monthIndex - 1])}
        />
        <Text strong style={{ fontSize: 13 }}>
          {year} 年 {month} 月
        </Text>
        <Button
          size="small"
          type="text"
          icon={<RightOutlined />}
          disabled={monthIndex < 0 || monthIndex >= months.length - 1}
          onClick={() => setViewMonth(months[monthIndex + 1])}
        />
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(7, 1fr)', gap: 3 }}>
        {WEEK_HEADERS.map((w) => (
          <div
            key={w}
            style={{
              textAlign: 'center',
              fontSize: 10.5,
              color: 'var(--pentad-muted, #8c8c8c)',
              paddingBottom: 2,
            }}
          >
            {w}
          </div>
        ))}
        {cells.map((cell, index) => {
          if (!cell.date) return <div key={`blank-${index}`} />;
          const flag = flags.get(cell.date);
          const isTrading = flag != null;
          const isToday = cell.date === today;
          const isPast = cell.date < today;
          const done = history.get(cell.date);
          const rebMark = isToday ? todayRebalanced : done != null;
          const tipParts = isPast
            ? [cell.date, done ? `实际换仓：${done.reason_text}` : '未换仓']
            : [
                cell.date,
                flag?.is_rebalance ? '轮动日资格（同状态换票）' : '',
                flag?.is_entry ? '偶数日资格（跨状态闸门）' : '',
                isToday ? '今天（动作见流水线）' : '',
              ].filter(Boolean);
          return (
            <div
              key={cell.date}
              title={isTrading || done ? tipParts.join(' · ') : `${cell.date} 非交易日`}
              style={{
                position: 'relative',
                textAlign: 'center',
                padding: '3px 0 2px',
                borderRadius: 6,
                minHeight: 34,
                border: isToday ? '1.5px solid var(--pentad-blue, #1677ff)' : '1px solid transparent',
                background: rebMark
                  ? 'rgba(250,173,20,0.16)'
                  : !isPast && flag?.is_rebalance
                    ? 'rgba(207,19,34,0.08)'
                    : 'transparent',
                opacity: isTrading || done ? 1 : 0.35,
              }}
            >
              <div style={{ fontSize: 11.5, lineHeight: '15px' }}>{cell.day}</div>
              <div style={{ fontSize: 9.5, height: 13, lineHeight: '13px' }}>
                {rebMark ? (
                  <span style={{ color: '#d48806', fontWeight: 700, fontSize: 9 }}>换</span>
                ) : isPast ? null : (
                  <>
                    {flag?.is_rebalance ? <span>🔁</span> : null}
                    {flag?.is_entry ? <span style={{ color: '#13c2c2' }}>●</span> : null}
                  </>
                )}
              </div>
            </div>
          );
        })}
      </div>
      <Text type="secondary" style={{ fontSize: 10.5, display: 'block', marginTop: 6 }}>
        过去只画事实：<span style={{ color: '#d48806', fontWeight: 700 }}>换</span> =
        实际换仓日（悬停看原因）；未来只画资格：🔁 轮动日、
        <span style={{ color: '#13c2c2' }}>●</span> 偶数日（蓝框=今天，灰显=非交易日）。
        突发转熊/转牛或拆分插队会产生网格外换仓。
      </Text>
    </div>
  );
}

/** 今日决策流水线卡：左侧走当前状态的决策步骤，右侧月历看节奏，底部列今日观察项。 */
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
            {calendar?.grid_days && calendar.grid_days.length > 0 && status ? (
              <MonthRhythmCalendar
                gridDays={calendar.grid_days}
                today={status.today}
                rebalanceHistory={calendar.rebalance_history ?? []}
                todayRebalanced={Boolean(src.is_rebalance)}
              />
            ) : null}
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
