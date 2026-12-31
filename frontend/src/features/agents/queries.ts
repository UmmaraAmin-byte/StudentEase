import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, call, type Run, type RunDetail } from '../../lib/api'

export const isWorking = (run: Pick<Run, 'status'>) => run.status === 'queued' || run.status === 'running'
export const isOver = (run: Pick<Run, 'status'>) => run.status === 'finished' || run.status === 'cancelled'

export const useRuns = (courseId: string) =>
  useQuery({
    queryKey: ['runs', courseId],
    queryFn: () =>
      call(api.GET('/api/v1/courses/{course_id}/agent-runs', { params: { path: { course_id: courseId } } })),
    refetchInterval: ({ state }) => (state.data?.some(isWorking) ? 2000 : false),
  })

const at = (id: string) => ({ params: { path: { run_id: id } } })

export const useRun = (id: string) =>
  useQuery({
    queryKey: ['run', id],
    queryFn: () => call(api.GET('/api/v1/agent-runs/{run_id}', at(id))),
    refetchOnMount: 'always',
    refetchInterval: ({ state }) => (state.data && isWorking(state.data) ? 1500 : false),
  })

export function useStartRun(courseId: string, onDone: (run: Run) => void) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: (goal: string) =>
      call(
        api.POST('/api/v1/courses/{course_id}/agent-runs', {
          params: { path: { course_id: courseId } },
          body: { goal },
        }),
      ),
    onSuccess: async (run) => {
      await queries.invalidateQueries({ queryKey: ['runs', courseId] })
      onDone(run)
    },
  })
}

type Step = { kind: 'reply'; text: string } | { kind: 'cancel' } | { kind: 'resume' }

export function useMoveRun(run: RunDetail) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: (step: Step) => {
      if (step.kind === 'reply')
        return call(api.POST('/api/v1/agent-runs/{run_id}/reply', { ...at(run.id), body: { text: step.text } }))
      if (step.kind === 'cancel') return call(api.POST('/api/v1/agent-runs/{run_id}/cancel', at(run.id)))
      return call(api.POST('/api/v1/agent-runs/{run_id}/resume', at(run.id)))
    },
    onSuccess: async (saved) => {
      queries.setQueryData(['run', run.id], saved)
      await queries.invalidateQueries({ queryKey: ['runs', run.course_id] })
      await queries.invalidateQueries({ queryKey: ['plan', run.course_id] })
    },
  })
}
