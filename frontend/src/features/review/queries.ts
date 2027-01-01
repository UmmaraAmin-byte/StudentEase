import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, call, type Card } from '../../lib/api'

export const useDeck = (courseId: string) =>
  useQuery({
    queryKey: ['cards', courseId],
    queryFn: () =>
      call(api.GET('/api/v1/courses/{course_id}/cards', { params: { path: { course_id: courseId } } })),
    // A round keeps its cards until the student starts the next one.
    staleTime: Infinity,
    gcTime: 0,
  })

export const useMistakes = (courseId: string) =>
  useQuery({
    queryKey: ['mistakes', courseId],
    queryFn: () =>
      call(api.GET('/api/v1/courses/{course_id}/mistakes', { params: { path: { course_id: courseId } } })),
    refetchOnMount: 'always',
  })

export const useCardsWaiting = () =>
  useQuery({
    queryKey: ['cards-waiting'],
    queryFn: () => call(api.GET('/api/v1/me/cards')),
    refetchOnMount: 'always',
  })

export function useReviewCard(courseId: string) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: ({ card, right }: { card: Card; right: boolean }) =>
      call(
        api.POST('/api/v1/courses/{course_id}/cards', {
          params: { path: { course_id: courseId } },
          body: card.question_id
            ? { question_id: card.question_id, right }
            : { topic_id: card.topic_id, chunk_id: card.chunk_id, right },
        }),
      ),
    onSuccess: () => queries.invalidateQueries({ queryKey: ['cards-waiting'] }),
  })
}
