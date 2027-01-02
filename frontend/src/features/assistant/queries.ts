import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, call, type Conversation, type Depth, type Message } from '../../lib/api'

export const useConversations = (courseId: string) =>
  useQuery({
    queryKey: ['conversations', courseId],
    queryFn: () =>
      call(
        api.GET('/api/v1/courses/{course_id}/conversations', { params: { path: { course_id: courseId } } }),
      ),
  })

const path = (id: string) => ({ params: { path: { conversation_id: id } } })

export const useMessages = (id: string | undefined) =>
  useQuery({
    queryKey: ['messages', id],
    enabled: Boolean(id),
    queryFn: () => call(api.GET('/api/v1/conversations/{conversation_id}/messages', path(id!))),
  })

// A reload also stops the request, but the server still finishes the answer and saves it.
let leaving = false
window.addEventListener('pagehide', () => (leaving = true))
window.addEventListener('pageshow', () => (leaving = false))

type Asked = { conversation?: Conversation; topicId: string | null; depth: Depth; text: string }

/** Starts the conversation with the first question, so empty ones are never kept. */
export function useAsk(courseId: string, onStarted: (id: string) => void) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: async ({ conversation, topicId, depth, text }: Asked) => {
      const id =
        conversation?.id ??
        (
          await call(
            api.POST('/api/v1/courses/{course_id}/conversations', {
              params: { path: { course_id: courseId } },
              body: { topic_id: topicId, depth },
            }),
          )
        ).id
      try {
        const added = await call(
          api.POST('/api/v1/conversations/{conversation_id}/messages', { ...path(id), body: { text } }),
        )
        return { id, added }
      } catch (error) {
        if (!conversation && !leaving) await api.DELETE('/api/v1/conversations/{conversation_id}', path(id)).catch(() => {})
        throw error
      }
    },
    onSuccess: async ({ id, added }) => {
      queries.setQueryData<Message[]>(['messages', id], (old = []) => [...old, ...added])
      await queries.invalidateQueries({ queryKey: ['conversations'] })
      onStarted(id)
    },
  })
}

export function useSetDepth() {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: ({ id, depth }: { id: string; depth: Depth }) =>
      call(api.PATCH('/api/v1/conversations/{conversation_id}', { ...path(id), body: { depth } })),
    onSuccess: () => queries.invalidateQueries({ queryKey: ['conversations'] }),
  })
}

export function useDeleteConversation(onDone: () => void) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => call(api.DELETE('/api/v1/conversations/{conversation_id}', path(id))),
    onSuccess: async () => {
      onDone()
      await queries.invalidateQueries({ queryKey: ['conversations'] })
    },
  })
}
