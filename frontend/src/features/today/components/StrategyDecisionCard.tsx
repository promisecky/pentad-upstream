import { Alert, Card, Empty, Space, Tag, Typography } from 'antd';
import { Link } from 'react-router-dom';
import type {
  TodayAllweatherPreview,
  TodayCalendar,
  TodayOfficial,
  TodaySegment,
  TodayStatus,
  TodayStrategySection,
} from '@/api/types/today';
import { DOCS_PATH } from '@/app/routes';
import { fmtNum, fmtPct, fmtSignedPct } from '@/shared/format';
import { AllweatherSummary, Warnings } from './AllweatherParts';
import MergedTable from './MergedTable';
import { buildMergedRows } from './mergedRows';
import {
  dataSourceText,
  officialVerdict,
  pnlUnavailable,
  previewVerdict,
  priceModeText,
  reasonLabel,
  statusMeta,
} from './allweatherView';

function cardTitle(section: TodayStrategySection, status?: TodayStatus): string {
  if (section.mode === 'preview') {
    return status?.mode === 'pending_settlement'
      ? '全天候策略 · 盘后预估（待结算）'
      : '全天候策略 · 今日预估';
  }
  return status?.mode === 'settled' ? '全天候策略 · 今日正式记录' : '全天候策略 · 最近正式记录';
}

function segmentLine(segment?: TodaySegment, isRebalance?: boolean | null): string | null {
  if (!segment?.start_date) return null;
  const total = segment.portfolio_return == null ? '' : ` · ${fmtSignedPct(segment.portfolio_return)}`;
  const nav =
    segment.portfolio_nav_start != null && segment.portfolio_nav_end != null
      ? ` · 净值 ${fmtNum(segment.portfolio_nav_start, 4)} → ${fmtNum(segment.portfolio_nav_end, 4)}`
      : '';
  if (segment.mode === 'closed') {
    return `上一段 ${segment.start_date}→${segment.end_date} · ${segment.trading_days} 个交易日${total}${nav} · 已结束`;
  }
  if (isRebalance || segment.trading_days <= 1) return null;
  return `本段 ${segment.start_date}→${segment.end_date} · ${segment.trading_days} 个交易日${total}${nav}`;
}

/**
 * 主卡按用户问题回答：今天该做什么、组合怎样、盈亏从哪来、下次何时调仓。
 * 盘中用「最近正式持仓 + 当前可用宏观/排名」预估；结算后直接使用正式记录。
 */
export default function StrategyDecisionCard({
  section,
  segment,
  status,
  calendar,
  loading,
  error,
}: {
  section?: TodayStrategySection;
  segment?: TodaySegment;
  status?: TodayStatus;
  calendar?: TodayCalendar;
  loading?: boolean;
  error?: unknown;
}) {
  if (error) {
    return <Alert type="error" showIcon message="全天候策略加载失败" description={String(error)} />;
  }
  if (!section || !section.data) {
    return (
      <Card size="small" title="全天候策略" loading={loading}>
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无策略数据" />
      </Card>
    );
  }

  const isPreview = section.mode === 'preview';
  const preview = isPreview ? (section.data as TodayAllweatherPreview) : null;
  const official = isPreview ? null : (section.data as TodayOfficial);
  const payload = preview ?? official;
  if (!payload) {
    return <Card size="small" title="全天候策略" loading={loading} />;
  }

  const statusCode = preview ? (preview.data_status ?? preview.status) : official?.data_status;
  const dataStatus = statusMeta(statusCode);
  const blocked = statusCode === 'blocked';
  const unavailable = pnlUnavailable(payload.pnl, preview?.price_mode);
  const verdict = preview ? previewVerdict(preview) : officialVerdict(official!);
  const isRebalance = Boolean(payload.is_rebalance);
  const lastRebalance = preview
    ? (preview.last_rebalance_date_start ?? preview.last_rebalance_date)
    : isRebalance
      ? (segment?.mode === 'closed' ? segment.start_date : official?.last_rebalance_date)
      : official?.last_rebalance_date;
  const next = calendar?.next_rebalance_date;
  const remaining = calendar?.trading_days_to_rebalance;
  const segmentReturns = !isPreview && !isRebalance && (segment?.trading_days ?? 0) > 1;
  const rows = buildMergedRows(payload, segment, { isRebalance, segmentReturns });
  // 正式记录和盘中换仓的明细已由下方「当前持仓 / 换仓情况」两卡完整展示；
  // 主卡仅在盘中非换仓日保留预估持仓明细（否则该明细没有其它展示位置）。
  const showDetailTable = isPreview && !isRebalance;
  const showAction = isRebalance || (payload.trades?.length ?? 0) > 0;
  const positionsCount = preview ? (preview.positions?.length ?? 0) : official?.positions_count;
  const priceLabel =
    preview?.price_mode === 'intraday' || preview?.price_mode === 'mixed'
      ? '现价'
      : preview?.price_mode === 'carried_close'
        ? '最近收盘'
        : '收盘';
  const warnings = [
    ...(payload.warnings ?? []),
    ...(preview?.skipped ?? []).map((item) => ({
      code: `skipped_${item.code}`,
      text: `目标买入缺当日价格，未生成交易：${item.code}${item.name ? ` ${item.name}` : ''}`,
    })),
  ];
  const period = segmentLine(segment, isRebalance);
  const todayIsRebalance = Boolean(calendar?.is_rebalance_day);
  const isLiveToday =
    status?.mode === 'intraday' ||
    status?.mode === 'pending_settlement' ||
    status?.mode === 'settled';
  const hasTradesToday = isLiveToday && (payload.trades?.length ?? 0) > 0;
  const rhythmNote = todayIsRebalance
    ? '今日为调仓日，结算后按目标换仓'
    : hasTradesToday
      ? '今日非固定调仓日，但触发策略切换，按下方结论执行'
      : '今日非调仓日，持仓不变';

  return (
    <Card
      size="small"
      title={cardTitle(section, status)}
      extra={
        <Space wrap size={6}>
          <Tag color={isPreview ? 'processing' : 'green'}>
            {isPreview ? '预估 · 不落库' : '已结算 · 已落库'}
          </Tag>
          {statusCode && statusCode !== 'ok' && (
            <Tag color={dataStatus.color}>数据{dataStatus.text}</Tag>
          )}
          <Tag>
            {isPreview ? '预估日' : '记录日'} {payload.date ?? '—'}
          </Tag>
          <Link
            to={`${DOCS_PATH}/strategy-overview`}
            style={{ fontSize: 12, color: 'var(--pentad-blue)' }}
          >
            策略说明 →
          </Link>
        </Space>
      }
    >
      <AllweatherSummary
        state={payload.state}
        stateBefore={payload.state_before}
        regime={payload.regime}
        nav={payload.nav}
        navStart={payload.nav_start}
        dayReturn={payload.day_return}
        dayReturnTitle={isRebalance ? '当日收益（换仓前）' : '当日收益'}
        unavailable={unavailable}
      />

      <Space wrap size={12} style={{ marginTop: 10, fontSize: 12 }}>
        <span>
          {isRebalance ? '本次调仓' : '上次调仓'} {isRebalance ? (payload.date ?? '—') : (lastRebalance ?? '—')}
        </span>
        {payload.overlay_exposure != null && (
          <span>暴露路径信号 {fmtPct(payload.overlay_exposure, 1)}</span>
        )}
        {payload.theme_risk_multiplier != null && (
          <span>结构乘数 {fmtPct(payload.theme_risk_multiplier, 1)}</span>
        )}
        {payload.days_since_rebalance != null && (
          <span>距上次调仓 {payload.days_since_rebalance} 个交易日</span>
        )}
        {next ? (
          <span>
            下次调仓 {next}
            {remaining != null ? `（还剩 ${remaining} 个交易日）` : ''}
          </span>
        ) : (
          <span>调仓网格：每 5 个交易日</span>
        )}
        {preview?.previous_state_date && (
          <span>开盘前基准 {preview.previous_state_date} 收盘</span>
        )}
        {preview && (
          <span>
            宏观 {dataSourceText(preview.macro_source)} · 排名 {dataSourceText(preview.ranking_source)}
            {preview.ranking_date ? `（${preview.ranking_date}）` : ''}
          </span>
        )}
        {preview && (
          <span>
            行情 {priceModeText(preview.price_mode)} {preview.quote_as_of ?? ''}
          </span>
        )}
        {!isPreview && <span>生成于 {official?.created_at ?? '—'}</span>}
      </Space>

      <Space wrap size={6} style={{ marginTop: 8, fontSize: 12 }}>
        <Tag color="blue" style={{ marginInlineEnd: 0 }}>
          调仓节奏
        </Tag>
        <Typography.Text strong style={{ fontSize: 12 }}>
          每 5 个交易日一轮回，不是每天调仓
        </Typography.Text>
        <Typography.Text
          type={todayIsRebalance ? undefined : 'secondary'}
          strong={todayIsRebalance}
          style={{
            fontSize: 12,
            color: todayIsRebalance ? 'var(--pentad-amber)' : undefined,
          }}
        >
          · {rhythmNote}
        </Typography.Text>
      </Space>

      {period && (
        <Typography.Text type="secondary" style={{ display: 'block', marginTop: 6, fontSize: 12 }}>
          {period}
        </Typography.Text>
      )}

      <Alert
        style={{ marginTop: 12 }}
        type={verdict.tone}
        showIcon
        message={verdict.title}
        description={
          <>
            {reasonLabel(payload)}
            <br />
            {verdict.detail}
          </>
        }
      />

      {showDetailTable ? (
        <div style={{ marginTop: 16 }}>
          <MergedTable
            rows={rows}
            isRebalance={isRebalance}
            showAction={showAction}
            showSegment={segmentReturns}
            blocked={blocked}
            unavailable={unavailable}
            priceLabel={priceLabel}
            positionsCount={positionsCount}
            cashWeight={payload.cash_weight}
            cashWeightStart={payload.cash_weight_start}
            contributionSum={payload.contribution_sum}
            dayReturn={payload.day_return}
            turnover={payload.turnover}
          />
        </div>
      ) : null}
      <Warnings warnings={warnings} />
    </Card>
  );
}
