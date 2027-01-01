import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, call, type StudyTask } from '../../lib/api'

export const usePlan = (courseId: string) =>
  useQuery({
    queryKey: ['plan', courseId],
    queryFn: () =>
      call(api.GET('/api/v1/courses/{course_id}/plan', { params: { path: { course_id: courseId } } })),
    refetchOnMount: 'always',
    refetchInterval: ({ state }) => (state.data?.working_run_id ? 1500 : false),
  })

export const useToday = () =>
  useQuery({ queryKey: ['today'], queryFn: () => call(api.GET('/api/v1/me/today')), refetchOnMount: 'always' })

function useRefresh() {
  const queries = useQueryClient()
  return () =>
    Promise.all(
      ['plan', 'task', 'today', 'run', 'runs', 'notices'].map((key) => queries.invalidateQueries({ queryKey: [key] })),
    )
}

export const useStudy = (taskId: string) =>
  useQuery({
    queryKey: ['task', taskId],
    queryFn: () => call(api.GET('/api/v1/study-tasks/{task_id}', { params: { path: { task_id: taskId } } })),
    // The task may have been done by a quiz meanwhile.
    refetchOnMount: 'always',
  })

export function useChangeTask() {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: ({ id, ...body }: { id: string; status?: StudyTask['status']; due_on?: string }) =>
      call(api.PATCH('/api/v1/study-tasks/{task_id}', { params: { path: { task_id: id } }, body })),
    onSuccess: refresh,
  })
}

export function useDecide(approvalId: string) {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: (approve: boolean) =>
      call(
        api.POST('/api/v1/approvals/{approval_id}', {
          params: { path: { approval_id: approvalId } },
          body: { approve },
        }),
      ),
    // Also after a refusal: the proposal may have been withdrawn meanwhile.
    onSettled: refresh,
  })
}

export function useUndo(courseId: string) {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: () =>
      call(api.POST('/api/v1/courses/{course_id}/plan/undo', { params: { path: { course_id: courseId } } })),
    onSuccess: refresh,
  })
}
