import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { fetchCalendar, fetchCalendarRefresh, startCalendarRefresh } from '../api/client';

export function useCalendar(start: string, end: string) {
  return useQuery({
    queryKey: ['calendar', start, end],
    queryFn: () => fetchCalendar(start, end),
  });
}

export function useCalendarRefreshStatus() {
  return useQuery({
    queryKey: ['calendar', 'refresh-status'],
    queryFn: fetchCalendarRefresh,
    refetchInterval: (query) => (query.state.data?.state === 'running' ? 1500 : 3000),
    refetchIntervalInBackground: true,
  });
}

export function useStartCalendarRefresh() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: startCalendarRefresh,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['calendar', 'refresh-status'] }),
  });
}
