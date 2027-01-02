import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, call } from '../../lib/api'

const KEY = ['model']

export const useModel = () =>
  useQuery({
    queryKey: KEY,
    queryFn: () => call(api.GET('/api/v1/model')),
    refetchOnMount: 'always',
    // A training takes a few seconds, or a minute with many students.
    refetchInterval: ({ state }) =>
      [state.data?.practice, state.data?.runs[0]].some((r) => r?.status === 'running') ? 1500 : false,
  })

export function usePractice() {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: (students: 15 | 60 | 150) => call(api.POST('/api/v1/model/practice', { body: { students } })),
    onSettled: () => queries.invalidateQueries({ queryKey: KEY }),
  })
}

export function useAllow() {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: async (model_training: boolean) => {
      const { ai_available: _, free_key: __, ...given } = await call(api.GET('/api/v1/me/consents'))
      return call(api.PUT('/api/v1/me/consents', { body: { ...given, model_training } }))
    },
    onSuccess: (saved) => {
      queries.setQueryData(['consents'], saved)
      return queries.invalidateQueries({ queryKey: KEY })
    },
  })
}
