import { useQuery } from '@tanstack/react-query';
import { fetchRecordsOverview } from './api';

export function useRecordsOverview(start?: string | null, end?: string | null) {
  return useQuery({
    queryKey: ['records', 'overview', start ?? null, end ?? null],
    queryFn: () => fetchRecordsOverview(start, end),
    staleTime: 60_000,
  });
}
