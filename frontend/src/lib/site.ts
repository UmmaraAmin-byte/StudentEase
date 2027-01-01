import { useQuery } from '@tanstack/react-query'

import { api, call } from './api'

/** What a visitor may know about this server: who runs it, and what a pass costs. */
export function useSite() {
  return useQuery({
    queryKey: ['site'],
    queryFn: () => call(api.GET('/api/v1/site')),
    staleTime: Infinity,
  })
}
