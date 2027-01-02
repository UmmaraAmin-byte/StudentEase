import { queryOptions, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, call, type AssessmentDetail, type NewAssessment } from '../../lib/api'

export const testsOf = (courseId: string) =>
  queryOptions({
    queryKey: ['tests', courseId],
    queryFn: () =>
      call(api.GET('/api/v1/courses/{course_id}/assessments', { params: { path: { course_id: courseId } } })),
    refetchInterval: ({ state }) => (state.data?.some((t) => t.stage === 'preparing') ? 2000 : false),
  })

export const useTests = (courseId: string) => useQuery(testsOf(courseId))

/** What a practice test of each kind holds, and how many documents show the teacher's style. */
export const usePapers = (courseId: string) =>
  useQuery({
    queryKey: ['papers', courseId],
    queryFn: () =>
      call(api.GET('/api/v1/courses/{course_id}/papers', { params: { path: { course_id: courseId } } })),
    refetchOnMount: 'always',
  })

const at = (id: string) => ({ params: { path: { assessment_id: id } } })

export const useTest = (id: string) =>
  useQuery({
    queryKey: ['test', id],
    queryFn: () => call(api.GET('/api/v1/assessments/{assessment_id}', at(id))),
    // Old answers and an old clock must not be shown when the student comes back.
    gcTime: 0,
    // A running exam holds answers that are not sent yet, so it is not replaced from outside.
    refetchOnWindowFocus: ({ state }) => state.data?.stage !== 'in_progress',
    refetchInterval: ({ state }) =>
      state.data?.stage === 'preparing' || (state.data?.stage === 'marking' && !state.data.note)
        ? 2000
        : false,
  })

export function useCreateTest(courseId: string, onDone: (id: string) => void) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: (body: NewAssessment) =>
      call(
        api.POST('/api/v1/courses/{course_id}/assessments', {
          params: { path: { course_id: courseId } },
          body,
        }),
      ),
    onSuccess: async (made) => {
      await queries.invalidateQueries({ queryKey: ['tests'] })
      onDone(made.id)
    },
  })
}

export function useDeleteTest(onDone: () => void) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => call(api.DELETE('/api/v1/assessments/{assessment_id}', at(id))),
    onSuccess: async () => {
      onDone()
      await queries.invalidateQueries({ queryKey: ['tests'] })
    },
  })
}

function useMoveTest(id: string, move: () => Promise<AssessmentDetail>) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: move,
    onSuccess: async (test) => {
      queries.setQueryData(['test', id], test)
      await queries.invalidateQueries({ queryKey: ['tests'] })
    },
  })
}

export const useStart = (id: string) =>
  useMoveTest(id, () => call(api.POST('/api/v1/assessments/{assessment_id}/start', at(id))))

export const useSubmit = (id: string, before: () => Promise<unknown> = async () => {}) =>
  useMoveTest(id, async () => {
    await before()
    return call(api.POST('/api/v1/assessments/{assessment_id}/submit', at(id)))
  })

export const useNextQuestion = (id: string) =>
  useQuery({
    queryKey: ['next', id],
    queryFn: () => call(api.GET('/api/v1/assessments/{assessment_id}/next', at(id))),
    staleTime: Infinity,
    gcTime: 0,
  })

export const saveAnswer = (id: string, itemId: string, text: string, ms: number) =>
  call(
    api.PUT('/api/v1/assessments/{assessment_id}/answers/{item_id}', {
      params: { path: { assessment_id: id, item_id: itemId } },
      body: { text, response_ms: Math.round(ms) },
    }),
  )

export const useResult = (id: string) =>
  useQuery({
    queryKey: ['result', id],
    queryFn: () => call(api.GET('/api/v1/assessments/{assessment_id}/result', at(id))),
  })

export function useReview(testId: string, onDone: () => void) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: ({ answerId, reason }: { answerId: string; reason: string }) =>
      call(
        api.POST('/api/v1/answers/{answer_id}/review', {
          params: { path: { answer_id: answerId } },
          body: { reason },
        }),
      ),
    onSuccess: async () => {
      await queries.invalidateQueries({ queryKey: ['result', testId] })
      await queries.invalidateQueries({ queryKey: ['tests'] })
      onDone()
    },
  })
}
