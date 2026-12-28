import { Space, Typography } from 'antd';
import { fmtMoney } from '@/shared/money';
import { fmtPct, QUANTITY_COLOR } from '@/shared/format';
import { summarizeSizing, type SizingInput } from '../positionSizing';

export default function SizingSummary({
  amount,
  rows,
  cashWeight,
}: {
  amount?: number | null;
  rows: SizingInput[];
  cashWeight?: number | null;
}) {
  if (amount == null || !Number.isFinite(amount) || amount <= 0) return null;
  const summary = summarizeSizing(rows, amount, cashWeight);
  return (
    <div
      style={{
        marginBottom: 10,
        padding: '8px 10px',
        border: '1px solid var(--pentad-border)',
        borderRadius: 6,
        background: 'var(--pentad-table-head)',
      }}
    >
      <Space wrap size={16} style={{ fontSize: 12 }}>
        <span>
          仓位金额{' '}
          <b style={{ fontVariantNumeric: 'tabular-nums' }}>{fmtMoney(amount)}</b>
        </span>
        <span>
          持仓实际{' '}
          <b style={{ color: QUANTITY_COLOR, fontVariantNumeric: 'tabular-nums' }}>
            {fmtMoney(summary.investedAmount)}
          </b>
        </span>
        <span>
          余留现金{' '}
          <b style={{ fontVariantNumeric: 'tabular-nums' }}>{fmtMoney(summary.remainingCash)}</b>
          {summary.remainingCashWeight != null ? (
            <Typography.Text type="secondary">（{fmtPct(summary.remainingCashWeight, 2)}）</Typography.Text>
          ) : null}
        </span>
        {summary.targetCashAmount != null ? (
          <Typography.Text type="secondary">
            目标现金 {fmtMoney(summary.targetCashAmount)}
            {summary.roundingCash != null ? ` · 整手余留 ${fmtMoney(summary.roundingCash)}` : ''}
          </Typography.Text>
        ) : null}
      </Space>
      {summary.missingPriceCount > 0 ? (
        <Typography.Text type="warning" style={{ display: 'block', marginTop: 4, fontSize: 12 }}>
          {summary.missingPriceCount} 只标的缺少价格，整手与余留现金无法完整汇总。
        </Typography.Text>
      ) : null}
      {summary.stalePriceCount > 0 && summary.missingPriceCount === 0 ? (
        <Typography.Text type="secondary" style={{ display: 'block', marginTop: 4, fontSize: 12 }}>
          含 {summary.stalePriceCount} 只陈旧价，按最新可得价测算。
        </Typography.Text>
      ) : null}
    </div>
  );
}
