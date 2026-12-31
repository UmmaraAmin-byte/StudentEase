import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, call } from '../../lib/api'

export const useNotices = () =>
  useQuery({
    queryKey: ['notices'],
    queryFn: () => call(api.GET('/api/v1/me/notifications')),
    refetchInterval: 60_000,
  })

/** Mark one message as read, or all of them. */
export function useRead() {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: (id: string | null) =>
      id
        ? call(api.PATCH('/api/v1/notifications/{notice_id}', { params: { path: { notice_id: id } } }))
        : call(api.POST('/api/v1/me/notifications/read')),
    onSuccess: () => queries.invalidateQueries({ queryKey: ['notices'] }),
  })
}
