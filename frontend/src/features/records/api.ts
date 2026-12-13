import { getJson } from '@/api/client';
import type { RecordsOverview } from '@/api/types';

/** 记录页区间走势：只读全天候状态序列。 */
export const fetchRecordsOverview = (start?: string | null, end?: string | null) => {
  const search = new URLSearchParams();
  if (start) search.set('start', start);
  if (end) search.set('end', end);
  const suffix = search.toString();
  // 全历史首次冷加载约 730KB gzip，移动网络下给足 60 秒。
  return getJson<RecordsOverview>(`/api/records/overview${suffix ? `?${suffix}` : ''}`, 60_000);
};
