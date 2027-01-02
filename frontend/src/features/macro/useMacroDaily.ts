import { useQuery } from '@tanstack/react-query';
import { fetchHpiQuadrant, fetchMacroDaily, fetchMacroHistory } from '@/api/client';

/** 数据字典 · 宏观事实分页；只读 fact_macro_daily。 */
export function useMacroDaily(params: {
  page: number;
  pageSize: number;
  start?: string | null;
  end?: string | null;
}) {
  return useQuery({
    queryKey: ['macro', 'daily', params.page, params.pageSize, params.start ?? '', params.end ?? ''],
    queryFn: () => fetchMacroDaily(params),
    placeholderData: (previous) => previous,
  });
}

/** 宏观事实日线序列；供图表分析，只读。 */
export function useMacroHistory(params: {
  start?: string | null;
  end?: string | null;
}) {
  return useQuery({
    queryKey: ['macro', 'history', params.start ?? '', params.end ?? ''],
    queryFn: () => fetchMacroHistory(params),
    placeholderData: (previous) => previous,
  });
}

export function useHpiQuadrant(limit = 800) {
  return useQuery({
    queryKey: ['hpi-quadrant', limit],
    queryFn: () => fetchHpiQuadrant(limit),
    staleTime: 600_000,
    retry: false,
  });
}
