import { useQuery } from '@tanstack/react-query';
import { fetchMacroDaily } from '@/api/client';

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
