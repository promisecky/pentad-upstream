import { useQuery } from '@tanstack/react-query';
import { fetchAllWeatherDay, fetchAllWeatherDays } from '@/api/client';

export function useAllWeatherDays(params: {
  page: number;
  pageSize: number;
  status?: string | null;
}) {
  return useQuery({
    queryKey: ['allweather', 'days', params.page, params.pageSize, params.status ?? ''],
    queryFn: () => fetchAllWeatherDays(params),
    placeholderData: (previous) => previous,
  });
}

export function useAllWeatherDay(date: string | null) {
  return useQuery({
    queryKey: ['allweather', 'day', date ?? ''],
    queryFn: () => fetchAllWeatherDay(date as string),
    enabled: Boolean(date),
  });
}
