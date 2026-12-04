import { useQuery } from '@tanstack/react-query';
import { fetchArchitecture } from '../api/client';

export function useArchitecture() {
  return useQuery({
    queryKey: ['architecture'],
    queryFn: fetchArchitecture,
    staleTime: 300000,
  });
}
