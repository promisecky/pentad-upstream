import type { RecordsOverviewRow } from '@/api/types';
import { chartRegimeOf } from './recordsChartOption';

export interface DangerEpisode {
  startDate: string;
  endDate: string;
  startIndex: number;
  endIndex: number;
  days: number;
  /** 区间内沪深300收盘价的最大回撤；没有可比收盘时为 null。 */
  hs300Drawdown: number | null;
  /** 所选区间起点落在本段危险区间内部，实际时长可能更长。 */
  partialStart: boolean;
  /** 截止最新记录时仍处于危险状态。 */
  ongoing: boolean;
}

/** 找出执行口径下连续为熊市的区间，并计算区间内沪深300最大回撤。 */
export function findDangerEpisodes(rows: RecordsOverviewRow[]): DangerEpisode[] {
  const out: DangerEpisode[] = [];
  const push = (startIndex: number, endIndex: number) => {
    let peak: number | null = null;
    let worst = 0;
    let hasClose = false;
    for (let index = startIndex; index <= endIndex; index += 1) {
      const close = rows[index]?.hs300_close;
      if (close == null || !Number.isFinite(close)) continue;
      hasClose = true;
      peak = peak == null ? close : Math.max(peak, close);
      worst = Math.min(worst, close / peak - 1);
    }
    out.push({
      startDate: rows[startIndex].date,
      endDate: rows[endIndex].date,
      startIndex,
      endIndex,
      days: endIndex - startIndex + 1,
      hs300Drawdown: hasClose ? worst : null,
      partialStart: startIndex === 0,
      ongoing: endIndex === rows.length - 1,
    });
  };

  let start: number | null = null;
  for (let index = 0; index < rows.length; index += 1) {
    const danger = chartRegimeOf(rows[index]) === 'danger';
    if (danger && start == null) start = index;
    if (!danger && start != null) {
      push(start, index - 1);
      start = null;
    }
  }
  if (start != null) push(start, rows.length - 1);
  return out;
}
