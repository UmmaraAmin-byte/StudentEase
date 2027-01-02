import { useMutation, useQuery } from '@tanstack/react-query'

import { useSession } from '../../app/session'
import { api, call } from '../../lib/api'

export const SIZE = 20
export type Sort = 'number' | 'best_cgpa' | 'least_ready'
export type Filter = { q: string; semester: string; programme: string; sort: Sort; page: number }

export const useSamples = ({ q, semester, programme, sort, page }: Filter) =>
  useQuery({
    queryKey: ['samples', q, semester, programme, sort, page],
    queryFn: () =>
      call(
        api.GET('/api/v1/samples', {
          params: {
            query: {
              q,
              sort,
              limit: SIZE,
              offset: page * SIZE,
              ...(semester && { semester: Number(semester) }),
              ...(programme && { programme }),
            },
          },
        }),
      ),
    placeholderData: (old) => old,
  })

/** Goes on as the chosen invented student. */
export function useOpenStudent(then: () => void) {
  const { signIn } = useSession()
  return useMutation({
    mutationFn: (student_id: string) =>
      call(api.POST('/api/v1/samples/{student_id}/open', { params: { path: { student_id } } })),
    onSuccess: (token) => {
      signIn(token.access_token)
      then()
    },
  })
}
