import type { MacroIntraday } from '../../api/types';
import { useServerNow } from '../../hooks/useServerNow';
import CountdownBar from '../common/CountdownBar';
import { fmtDuration, fmtShanghaiClock } from '../common/time';

/** 盘中广度采样：跟随后端 15 秒采样节奏；盘前/午休提示下一次恢复采样。 */
export default function TodayBreadthProgress({
  data,
  updatedAt,
}: {
  data?: MacroIntraday;
  updatedAt: number;
}) {
  const intervalSec = data?.sample_interval_sec ?? 15;
  const nowMs = useServerNow(data?.server_now_ms, updatedAt);
  if (!data) return null;

  const active = Boolean(data.sampling_active);
  const next = data.next_sample_at_ms ?? null;
  const last = data.last_sample_at_ms ?? null;
  const lagMs = active && last ? nowMs - last : null;
  const lagging = lagMs != null && lagMs > intervalSec * 2000;
  const percent = active && last && next && next > last ? ((nowMs - last) / (next - last)) * 100 : 0;

  if (active) {
    return (
      <CountdownBar
        ariaLabel="盘中广度采样倒计时"
        label={`breadth 每 ${intervalSec} 秒采样`}
        nowMs={nowMs}
        targetMs={next}
        percent={percent}
        status={next == null ? '等待首次采样' : fmtDuration(next - nowMs)}
        detail={last == null ? '等待首次采样' : `最近采样 ${fmtShanghaiClock(last)}`}
        hint={lagging ? `采样滞后 ${Math.round((lagMs ?? 0) / 1000)}s` : undefined}
        tone={lagging ? 'var(--pentad-amber)' : undefined}
      />
    );
  }

  if (data.is_trading_day === false) {
    return (
      <CountdownBar
        ariaLabel="盘中广度采样状态"
        label={`breadth 每 ${intervalSec} 秒采样`}
        nowMs={nowMs}
        status="非交易日 · 暂停采样"
      />
    );
  }

  if (next != null) {
    return (
      <CountdownBar
        ariaLabel="盘中广度恢复采样倒计时"
        label={`距 ${fmtShanghaiClock(next)} 恢复采样`}
        nowMs={nowMs}
        targetMs={next}
        percent={0}
        status={fmtDuration(next - nowMs)}
        detail={data.is_previous ? '当前展示上一交易日走势' : '等待下一次采样'}
      />
    );
  }

  return (
    <CountdownBar
      ariaLabel="盘中广度采样状态"
      label={`breadth 每 ${intervalSec} 秒采样`}
      nowMs={nowMs}
      status="今日采样结束"
      detail={last == null ? undefined : `最近采样 ${fmtShanghaiClock(last)}`}
    />
  );
}
