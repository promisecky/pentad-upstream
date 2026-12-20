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

export function useAllWeatherDay(date: string | null, strategy?: string | null) {
  return useQuery({
    queryKey: ['allweather', 'day', date ?? '', strategy ?? 'allweather'],
    queryFn: () => fetchAllWeatherDay(date as string, strategy),
    enabled: Boolean(date),
  });
}
