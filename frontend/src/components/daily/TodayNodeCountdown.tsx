import type { StrategyOverview } from '../../api/types';
import { useServerNow } from '../../hooks/useServerNow';
import CountdownBar from '../common/CountdownBar';
import { fmtDuration } from '../common/time';

/** 下一换仓节点：倒计时到节点日 15:00 决策收盘，进度为本节点第 N/5 个交易日。 */
export default function TodayNodeCountdown({
  overview,
  updatedAt,
}: {
  overview: StrategyOverview;
  updatedAt: number;
}) {
  const nowMs = useServerNow(overview.server_now_ms, updatedAt);
  const target = overview.next_node_at_ms ?? null;
  if (target == null) return null;
  const length = overview.node_cycle_length ?? 5;
  const day = overview.node_cycle_day ?? 0;
  const percent = length > 0 ? (Math.min(day, length) / length) * 100 : 0;
  const remaining = target - nowMs;
  const passed = remaining <= 0;
  const nodeDate = overview.next_node ?? '—';

  return (
    <CountdownBar
      ariaLabel="下一换仓节点倒计时"
      label="距下一换仓决策收盘"
      nowMs={nowMs}
      targetMs={target}
      percent={passed ? 100 : percent}
      status={passed ? '决策收盘已到，等待 18:30 节点落库' : fmtDuration(remaining)}
      detail={`周期第 ${Math.min(day, length)}/${length} 个交易日 · 节点日 ${nodeDate}`}
      hint="15:00 为决策收盘；节点数据由 18:30 收盘链落库。"
      tone={passed ? 'var(--pentad-amber)' : undefined}
    />
  );
}
