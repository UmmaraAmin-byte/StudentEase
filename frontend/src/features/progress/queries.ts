import { useQuery } from '@tanstack/react-query'

import { api, call } from '../../lib/api'

export const useReadiness = (courseId: string) =>
  useQuery({
    queryKey: ['readiness', courseId],
    queryFn: () =>
      call(api.GET('/api/v1/courses/{course_id}/readiness', { params: { path: { course_id: courseId } } })),
    refetchOnMount: 'always',
  })

export const useAllReadiness = () =>
  useQuery({
    queryKey: ['readiness', 'all'],
    queryFn: () => call(api.GET('/api/v1/me/readiness')),
    refetchOnMount: 'always',
  })

export const useMastery = (courseId: string) =>
  useQuery({
    queryKey: ['mastery', courseId],
    queryFn: () =>
      call(api.GET('/api/v1/courses/{course_id}/mastery', { params: { path: { course_id: courseId } } })),
    refetchOnMount: 'always',
    // The prediction follows a finished test within seconds. It is not worth asking for longer.
    refetchInterval: ({ state }) => (state.data?.outdated && state.dataUpdateCount < 10 ? 3000 : false),
  })
