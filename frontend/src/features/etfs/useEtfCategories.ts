import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { EtfCategoriesQuery, EtfCategoryRule, EtfCategoryValue } from '@/api/types';
import {
  deleteEtfCategoryRule,
  fetchEtfCategories,
  saveEtfCategories,
  saveEtfCategoryRule,
} from '@/api/client';

export function useEtfCategories(params: EtfCategoriesQuery) {
  return useQuery({
    queryKey: ['etf-categories', params],
    queryFn: () => fetchEtfCategories(params),
    placeholderData: (previous) => previous,
    staleTime: 30_000,
  });
}

export function useSaveEtfCategories() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: saveEtfCategories,
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['etf-categories'] }),
        queryClient.invalidateQueries({ queryKey: ['etfs'] }),
      ]);
    },
  });
}

export function useSaveEtfCategoryRule() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (
      rule: Partial<EtfCategoryRule> & { pattern: string; category: EtfCategoryValue },
    ) => saveEtfCategoryRule(rule),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['etf-categories'] });
    },
  });
}

export function useDeleteEtfCategoryRule() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: deleteEtfCategoryRule,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['etf-categories'] });
    },
  });
}
