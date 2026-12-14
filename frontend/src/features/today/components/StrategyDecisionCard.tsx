import { Alert, Card, Empty, Space, Tag, Typography } from 'antd';
import { Link } from 'react-router-dom';
import type {
  TodayAllweatherPreview,
  TodayOfficial,
  TodaySegment,
  TodayStrategySection,
} from '@/api/types/today';
import { DOCS_PATH } from '@/app/routes';
import { fmtNum, fmtSignedPct, returnColor } from '@/shared/format';
import { AllweatherSummary, HoldingsTable, PnlTable, TradesTable, Warnings } from './AllweatherParts';
import {
  dataSourceText,
  officialVerdict,
  pnlUnavailable,
  previewVerdict,
  priceModeText,
  reasonLabel,
  statusMeta,
} from './allweatherView';

function SegmentLine({ segment }: { segment?: TodaySegment }) {
  if (!segment?.start_date || segment.portfolio_return == null) return null;
  const closed = segment.mode === 'closed';
  return (
    <Space wrap size={8} style={{ marginTop: 8, fontSize: 12 }}>
      <Tag color={closed ? 'gold' : 'processing'}>{closed ? '区间已结束' : '本段进行中'}</Tag>
      <span>
        本段收益{' '}
        <b style={{ color: returnColor(segment.portfolio_return) }}>
          {fmtSignedPct(segment.portfolio_return)}
        </b>
      </span>
      <span>
        {segment.start_date} → {segment.end_date} · {segment.trading_days} 个交易日
      </span>
      {segment.portfolio_nav_start != null && segment.portfolio_nav_end != null && (
        <span>
          净值 {fmtNum(segment.portfolio_nav_start, 4)} → {fmtNum(segment.portfolio_nav_end, 4)}
        </span>
      )}
      {closed && <span>新段从 {segment.end_date} 收盘开始 · 0 个交易日</span>}
    </Space>
  );
}

/**
 * 全天候策略输出：盘中用「最近正式持仓 + 当前可用宏观/排名」预估；结算后用正式记录。
 * 这里只回答「今天该做什么」，收益归因放在下方正式记录明细。
 */
export default function StrategyDecisionCard({
  section,
  segment,
  loading,
  error,
}: {
  section?: TodayStrategySection;
  segment?: TodaySegment;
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
  const status = statusMeta(statusCode);
  const blocked = statusCode === 'blocked';
  const unavailable = preview
    ? pnlUnavailable(preview.pnl, preview.price_mode)
    : pnlUnavailable(official?.pnl, null);
  const verdict = preview ? previewVerdict(preview) : officialVerdict(official!);
  const lastRebalance = preview
    ? (preview.last_rebalance_date_start ?? preview.last_rebalance_date)
    : official?.last_rebalance_date;
  const isRebalance = preview ? preview.is_rebalance : official?.is_rebalance;
  const trades = preview ? preview.trades : official?.trades;
  const targetPositions = preview?.positions ?? [];
  const previewPriceMode = preview?.price_mode ?? null;
  const previewPriceLabel =
    previewPriceMode === 'intraday'
      ? '现价'
      : previewPriceMode === 'mixed'
        ? '现价/收盘'
        : previewPriceMode === 'carried_close'
          ? '最近收盘'
          : '收盘';
  const previewPriceIsFresh = previewPriceMode === 'intraday' || previewPriceMode === 'mixed';

  return (
    <Card
      size="small"
      title={isPreview ? '全天候策略 · 今日预估' : '全天候策略 · 最近执行'}
      extra={
        <Space wrap size={6}>
          <Tag color={isPreview ? 'processing' : 'green'}>
            {isPreview ? '预估 · 不落库' : '已结算 · 已落库'}
          </Tag>
          <Tag color={statusCode === 'ok' ? 'default' : status.color}>数据{status.text}</Tag>
          <Tag>
            {isPreview ? '预估日' : '记录日'} {payload.date ?? '—'}
          </Tag>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            来源 {isPreview ? '盘中预估' : '正式记录'} · {section.as_of ?? '—'}
          </Typography.Text>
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
      <SegmentLine segment={segment} />

      {isRebalance && (
        <Typography.Text type="secondary" style={{ display: 'block', marginTop: 8, fontSize: 12 }}>
          当日收益按开盘前（换仓前）持仓计算；
          {isPreview
            ? '操作后目标持仓见本卡下方。'
            : '换仓后持仓与 ETF 级收益见下方「当前持仓与最近收益」卡。'}
        </Typography.Text>
      )}

      <Space wrap size={12} style={{ marginTop: 10, fontSize: 12 }}>
        {preview && (
          <span>
            开盘前基准 {preview.previous_state_date ? `${preview.previous_state_date} 收盘` : '—'}
          </span>
        )}
        {!isPreview && (
          <span>
            是否调仓：{official?.is_rebalance ? <Tag color="gold">调仓</Tag> : <Tag>未调仓</Tag>}
          </span>
        )}
        <span>
          {isRebalance ? '本次调仓日' : '上次调仓'}：{lastRebalance ?? '—'}
        </span>
        <span>
          距上次调仓：
          {payload.days_since_rebalance == null
            ? '—'
            : `${payload.days_since_rebalance} 个交易日`}
        </span>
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
      <Warnings warnings={payload.warnings} />

      <div style={{ marginTop: 16 }}>
        <TradesTable
          title={isPreview ? '操作清单' : '当日成交'}
          trades={trades}
          isRebalance={isRebalance}
          blocked={blocked}
          cashWeight={payload.cash_weight}
          turnover={payload.turnover}
          skipped={preview?.skipped}
          mode={isPreview ? 'preview' : 'official'}
        />
      </div>

      {isPreview && (
        <div style={{ marginTop: 16 }}>
          <HoldingsTable
            title={
              blocked
                ? '当前持仓（未能确认操作）'
                : isRebalance
                  ? '操作后持仓（目标）'
                  : previewPriceIsFresh
                    ? '当前持仓（盘中预估）'
                    : '收盘后持仓（继续持有）'
            }
            positions={targetPositions}
            cashWeight={preview?.cash_weight}
            blocked={blocked}
            priceLabel={previewPriceLabel}
          />
          <Typography.Text type="secondary" style={{ display: 'block', marginTop: 6, fontSize: 12 }}>
            {previewPriceIsFresh
              ? `${previewPriceLabel}为盘中最新行情；今日收盘执行后才会成为正式持仓，最近正式记录见下方「当前持仓与最近收益」卡。`
              : '目标持仓在今日收盘执行后才会成为正式持仓；当前实际持仓见下方「当前持仓与最近收益」卡。'}
          </Typography.Text>
          {preview && !unavailable && (preview.pnl?.length ?? 0) > 0 && (
            <div style={{ marginTop: 16 }}>
              <PnlTable
                title="今日收益归因"
                subtitle={`${preview.date ?? '今日'} 开盘前持仓${isRebalance ? '（换仓前）' : ''}；盘中实时涨跌，不落库`}
                rows={preview.pnl}
                contributionSum={preview.contribution_sum}
                dayReturn={preview.day_return}
                cashWeightStart={preview.cash_weight_start}
                blocked={blocked}
                priceMode={preview.price_mode}
              />
            </div>
          )}
        </div>
      )}
      {!isPreview && (
        <Typography.Text type="secondary" style={{ display: 'block', marginTop: 12, fontSize: 12 }}>
          该记录已落库；收盘后持仓与最近正式日收益归因见下方「当前持仓与最近收益」卡，完整成交/收益明细见页面底部的「最近正式记录明细」。
        </Typography.Text>
      )}
    </Card>
  );
}
