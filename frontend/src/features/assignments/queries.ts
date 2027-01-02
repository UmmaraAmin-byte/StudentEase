import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import {
  api,
  ApiError,
  call,
  type AssignmentDetail,
  type NewAssignment,
  type TemplateDetail,
  type TemplatePatch,
} from '../../lib/api'

const inCourse = (id: string) => ({ params: { path: { course_id: id } } })
const at = (id: string) => ({ params: { path: { assignment_id: id } } })
const part = (id: string) => ({ params: { path: { part_id: id } } })
const template = (id: string) => ({ params: { path: { template_id: id } } })

export const useAssignments = (courseId: string) =>
  useQuery({
    queryKey: ['assignments', courseId],
    queryFn: () => call(api.GET('/api/v1/courses/{course_id}/assignments', inCourse(courseId))),
    refetchInterval: ({ state }) => (state.data?.some((a) => a.stage === 'preparing') ? 3000 : false),
  })

export const useOpenAssignments = () =>
  useQuery({
    queryKey: ['assignments', 'open'],
    queryFn: () => call(api.GET('/api/v1/me/assignments')),
  })

export const useNextAssignment = (courseId: string) =>
  useQuery({
    queryKey: ['assignments', courseId, 'next'],
    queryFn: () => call(api.GET('/api/v1/courses/{course_id}/assignments/next', inCourse(courseId))),
  })

export const useAssignment = (id: string) =>
  useQuery({
    queryKey: ['assignment', id],
    queryFn: () => call(api.GET('/api/v1/assignments/{assignment_id}', at(id))),
    refetchInterval: ({ state }) => (state.data?.stage === 'preparing' ? 2000 : false),
  })

export function useCreateAssignment(courseId: string, onDone: (id: string) => void) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: (body: NewAssignment) =>
      call(api.POST('/api/v1/courses/{course_id}/assignments', { ...inCourse(courseId), body })),
    onSuccess: async (made) => {
      await Promise.all(
        ['assignments', 'templates', 'materials'].map((key) => queries.invalidateQueries({ queryKey: [key] })),
      )
      onDone(made.id)
    },
  })
}

/** Every change answers with the whole assignment, so the list of open points is always right. */
function useChange<Input>(id: string, change: (input: Input) => Promise<AssignmentDetail>) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: change,
    onSuccess: async (changed) => {
      queries.setQueryData(['assignment', id], changed)
      await queries.invalidateQueries({ queryKey: ['assignments'] })
    },
  })
}

type Cover = {
  title?: string
  number?: string
  teacher?: string
  due_on?: string | null
  template_id?: string
  handed_in?: boolean
}

export const useChangeAssignment = (id: string) =>
  useChange(id, (body: Cover) => call(api.PATCH('/api/v1/assignments/{assignment_id}', { ...at(id), body })))

export const useRetryDraft = (id: string) =>
  useChange<void>(id, () => call(api.POST('/api/v1/assignments/{assignment_id}/retry', at(id))))

export const useSavePart = (id: string, partId: string) =>
  useChange(id, (text: string) =>
    call(api.PATCH('/api/v1/assignment-parts/{part_id}', { ...part(partId), body: { text } })),
  )

export const useWriteAgain = (id: string, partId: string) =>
  useChange(id, (wish: string) =>
    call(api.POST('/api/v1/assignment-parts/{part_id}/again', { ...part(partId), body: { wish } })),
  )

export const useUndo = (id: string, partId: string) =>
  useChange<void>(id, () => call(api.POST('/api/v1/assignment-parts/{part_id}/undo', part(partId))))

export function useDeleteAssignment(onDone: () => void) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => call(api.DELETE('/api/v1/assignments/{assignment_id}', at(id))),
    onSuccess: async () => {
      onDone()
      await queries.invalidateQueries({ queryKey: ['assignments'] })
    },
  })
}

// --- Templates ---

export const useTemplates = () =>
  useQuery({ queryKey: ['templates'], queryFn: () => call(api.GET('/api/v1/assignment-templates')) })

export const useTemplate = (id: string) =>
  useQuery({
    queryKey: ['templates', id],
    queryFn: () => call(api.GET('/api/v1/assignment-templates/{template_id}', template(id))),
  })

function useTemplateChange<Input>(change: (input: Input) => Promise<TemplateDetail>, onDone?: (t: TemplateDetail) => void) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: change,
    onSuccess: async (changed) => {
      queries.setQueryData(['templates', changed.id], changed)
      onDone?.(changed)
      await queries.invalidateQueries({ queryKey: ['templates'], exact: true })
      await queries.invalidateQueries({ queryKey: ['assignment'] })
    },
  })
}

export const useAddTemplate = (onDone: (t: TemplateDetail) => void) =>
  useTemplateChange((file: File) => {
    const form = new FormData()
    form.append('file', file)
    // The generated type says "string" for a file, so it is replaced here.
    return call(api.POST('/api/v1/assignment-templates', { body: form as never, bodySerializer: () => form }))
  }, onDone)

export const useAddStarter = (onDone: (t: TemplateDetail) => void) =>
  useTemplateChange(
    (kind: 'assignment' | 'lab_report') =>
      call(api.POST('/api/v1/assignment-templates/starter', { body: { kind } })),
    onDone,
  )

export const useChangeTemplate = () =>
  useTemplateChange(({ id, body }: { id: string; body: TemplatePatch }) =>
    call(api.PATCH('/api/v1/assignment-templates/{template_id}', { ...template(id), body })),
  )

export function useDeleteTemplate(onDone: () => void) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => call(api.DELETE('/api/v1/assignment-templates/{template_id}', template(id))),
    onSuccess: async () => {
      onDone()
      await queries.invalidateQueries({ queryKey: ['templates'], exact: true })
      await queries.invalidateQueries({ queryKey: ['assignment'] })
    },
  })
}

// --- Files ---

export type Format = 'docx' | 'pdf'

/** A PDF is made on the server while this asks again. It takes some seconds. */
function useOpen(ask: (format: Format) => Promise<{ url: string | null }>) {
  return useMutation({
    mutationFn: async (format: Format) => {
      // Opened during the click, because browsers block a window that opens later.
      const tab = window.open('', '_blank')
      try {
        for (let tries = 0; tries < 120; tries++) {
          const { url } = await ask(format)
          if (url) {
            if (tab) {
              tab.opener = null
              tab.location.href = url
            } else window.location.href = url
            return
          }
          await new Promise((done) => setTimeout(done, 1000))
        }
        throw new ApiError(0, 'The PDF takes too long. Download the Word file instead.')
      } catch (error) {
        tab?.close()
        throw error
      }
    },
  })
}

export const useOpenFile = (id: string) =>
  useOpen((format) =>
    call(
      api.POST('/api/v1/assignments/{assignment_id}/file', {
        params: { path: { assignment_id: id }, query: { format } },
      }),
    ),
  )

export const useOpenSample = (id: string) =>
  useOpen((format) =>
    call(
      api.POST('/api/v1/assignment-templates/{template_id}/sample', {
        params: { path: { template_id: id }, query: { format } },
      }),
    ),
  )
