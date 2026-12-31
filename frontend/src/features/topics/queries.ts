import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, call } from '../../lib/api'

export const useTopicMap = (courseId: string) =>
  useQuery({
    queryKey: ['map', courseId],
    queryFn: () =>
      call(api.GET('/api/v1/courses/{course_id}/map', { params: { path: { course_id: courseId } } })),
    refetchInterval: ({ state }) =>
      state.data?.status === 'queued' || state.data?.status === 'processing' ? 2000 : false,
  })

function useMapChange<Input>(change: (input: Input) => Promise<unknown>, onDone?: () => void) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: change,
    onSuccess: async () => {
      await queries.invalidateQueries({ queryKey: ['map'] })
      onDone?.()
    },
  })
}

export const useBuildMap = (courseId: string) =>
  useMapChange<void>(() =>
    call(
      api.POST('/api/v1/courses/{course_id}/map/build', { params: { path: { course_id: courseId } } }),
    ),
  )

export type TopicValues = { name: string; exam_weight: number | null }

export const useSaveTopic = (courseId: string, topicId: string | undefined, onDone: () => void) =>
  useMapChange(
    (body: TopicValues): Promise<unknown> =>
      topicId
        ? call(api.PATCH('/api/v1/topics/{topic_id}', { params: { path: { topic_id: topicId } }, body }))
        : call(
            api.POST('/api/v1/courses/{course_id}/topics', {
              params: { path: { course_id: courseId } },
              body,
            }),
          ),
    onDone,
  )

export const useRemoveTopic = (onDone: () => void) =>
  useMapChange(
    (id: string) => call(api.DELETE('/api/v1/topics/{topic_id}', { params: { path: { topic_id: id } } })),
    onDone,
  )

export const useDecideLink = () =>
  useMapChange(({ id, agrees }: { id: string; agrees: boolean }) =>
    call(
      api.PATCH('/api/v1/topic-relationships/{link_id}', {
        params: { path: { link_id: id } },
        body: { agrees },
      }),
    ),
  )

export const useDismissConflict = () =>
  useMapChange((id: string) =>
    call(
      api.DELETE('/api/v1/topic-conflicts/{conflict_id}', { params: { path: { conflict_id: id } } }),
    ),
  )
