import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { clearReadModel, fetchArchitecture } from '../api/client';

export function useArchitecture() {
  return useQuery({
    queryKey: ['architecture'],
    queryFn: fetchArchitecture,
    staleTime: 300000,
  });
}

export function useClearReadModel() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => clearReadModel(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['strategy'] }),
  });
}
