import type { CSSProperties, ReactNode } from 'react';
import { fmtDuration } from './time';

interface Props {
  label: ReactNode;
  nowMs: number;
  targetMs?: number | null;
  percent?: number | null;
  indeterminate?: boolean;
  status?: ReactNode;
  detail?: ReactNode;
  hint?: ReactNode;
  tone?: string;
  ariaLabel: string;
}

/** 轻量倒计时/进度条：不依赖 antd Progress 的 0% 假进度，支持真正的 indeterminate 动画。 */
export default function CountdownBar({
  label,
  nowMs,
  targetMs,
  percent,
  indeterminate = false,
  status,
  detail,
  hint,
  tone,
  ariaLabel,
}: Props) {
  const remaining = targetMs == null ? null : Math.max(0, targetMs - nowMs);
  const value = Math.min(100, Math.max(0, percent ?? 0));
  const right = status ?? (remaining != null ? fmtDuration(remaining) : null);
  const style: CSSProperties | undefined = tone ? { background: tone } : undefined;

  return (
    <div className="countdown-bar" role="group" aria-label={ariaLabel}>
      <div className="countdown-bar__head">
        <span className="countdown-bar__label">{label}</span>
        {right != null && <span className="countdown-bar__right">{right}</span>}
      </div>
      <div
        className="countdown-bar__track"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={indeterminate ? undefined : Math.round(value)}
        aria-label={ariaLabel}
      >
        <div
          className={`countdown-bar__fill${indeterminate ? ' countdown-bar__fill--indeterminate' : ''}`}
          style={indeterminate ? undefined : { ...style, width: `${value}%` }}
        />
      </div>
      {(detail || hint) && (
        <div className="countdown-bar__detail">
          {detail}
          {detail && hint ? ' · ' : null}
          {hint}
        </div>
      )}
    </div>
  );
}
