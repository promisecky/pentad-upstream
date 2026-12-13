import { useQuery } from '@tanstack/react-query';
import { loadRecordsOverview, RECORDS_CACHE_VERSION } from './recordsCache';

export function useRecordsOverview(start?: string | null, end?: string | null) {
  return useQuery({
    queryKey: ['records', 'overview', RECORDS_CACHE_VERSION, start ?? null, end ?? null],
    queryFn: () => loadRecordsOverview(start, end),
    staleTime: 5 * 60_000,
  });
}
