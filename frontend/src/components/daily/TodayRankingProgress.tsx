import type { DailyLiveRanking, DailyLiveRefresh } from '../../api/types';
import { useServerNow } from '../../hooks/useServerNow';
import CountdownBar from '../common/CountdownBar';
import { fmtDuration, fmtShanghaiClock } from '../common/time';

const PHASE_LABEL: Record<string, string> = {
  starting: '准备刷新',
  picks: '拉取行情并预演',
  ranking: '构建全量排名',
  done: '完成',
  failed: '失败',
};

/** 全量排名：手动刷新阶段进度 + 缓存到期倒计时；不伪造百分比。 */
export default function TodayRankingProgress({
  live,
  ranking,
  rankingUpdatedAt,
  refresh,
  refreshUpdatedAt,
  fetching,
}: {
  live: boolean;
  ranking?: DailyLiveRanking;
  rankingUpdatedAt: number;
  refresh?: DailyLiveRefresh;
  refreshUpdatedAt: number;
  fetching: boolean;
}) {
  const serverNowMs = refresh?.server_now_ms ?? ranking?.server_now_ms;
  const updatedAt = refresh?.server_now_ms != null ? refreshUpdatedAt : rankingUpdatedAt;
  const nowMs = useServerNow(serverNowMs, updatedAt);
  if (!live) return null;

  if (refresh?.state === 'running') {
    const elapsed = refresh.elapsed_ms ?? (refresh.started_at_ms ? nowMs - refresh.started_at_ms : 0);
    const phase = refresh.phase ?? 'starting';
    const index = refresh.phase_index ?? 0;
    const total = refresh.phase_total ?? 2;
    return (
      <CountdownBar
        ariaLabel="全量排名计算进度"
        label="全量排名计算中"
        nowMs={nowMs}
        indeterminate
        detail={`${PHASE_LABEL[phase] ?? phase} · 第 ${index}/${total} 阶段 · 已用 ${fmtDuration(elapsed)}`}
        hint="收盘前自动确认；完成后倒计时会重新开始。"
      />
    );
  }

  if (refresh?.state === 'done' && ranking == null) {
    return (
      <CountdownBar
        ariaLabel="全量排名重取进度"
        label="刷新完成，正在重取排名"
        nowMs={nowMs}
        indeterminate
        hint="正在读取刷新后的排名结果。"
      />
    );
  }
  if (
    refresh?.state === 'done' &&
    ranking != null &&
    refresh.finished_at_ms != null &&
    (ranking.computed_at_ms ?? 0) < refresh.finished_at_ms &&
    fetching
  ) {
    return (
      <CountdownBar
        ariaLabel="全量排名重取进度"
        label="刷新完成，正在重取排名"
        nowMs={nowMs}
        indeterminate
        hint="正在读取刷新后的排名结果。"
      />
    );
  }

  const computed = ranking?.computed_at_ms;
  const expires = ranking?.expires_at_ms;
  if (computed == null || expires == null) {
    if (fetching) {
      return (
        <CountdownBar
          ariaLabel="全量排名计算进度"
          label="正在计算全量排名"
          nowMs={nowMs}
          indeterminate
        />
      );
    }
    return null;
  }

  const total = Math.max(1, expires - computed);
  const percent = ((nowMs - computed) / total) * 100;
  const expired = nowMs >= expires;
  if (expired && fetching) {
    return (
      <CountdownBar
        ariaLabel="全量排名计算进度"
        label="缓存已过期，正在重新计算"
        nowMs={nowMs}
        indeterminate
        detail={`最近计算 ${fmtShanghaiClock(computed)}`}
      />
    );
  }

  const failed = refresh?.state === 'failed';
  return (
    <CountdownBar
      ariaLabel="全量排名刷新倒计时"
      label="距下次全量排名刷新"
      nowMs={nowMs}
      targetMs={expires}
      percent={percent}
      status={expired ? '缓存已过期，等待重算' : fmtDuration(expires - nowMs)}
      detail={`最近计算 ${fmtShanghaiClock(computed)} · 缓存 ${ranking?.ttl_sec ?? 600}s`}
      hint={failed ? `上次手动刷新失败：${refresh?.error ?? '未知错误'}` : undefined}
      tone={failed ? 'var(--pentad-amber)' : undefined}
    />
  );
}
