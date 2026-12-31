import { keepPreviousData, useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, call, type Category, type MaterialStatus } from '../../lib/api'
import type { PickedFile } from './files'

const PAGE = 100
const working = (status: MaterialStatus) => status === 'queued' || status === 'processing'

export const useMaterials = (courseId: string) =>
  useInfiniteQuery({
    queryKey: ['materials', courseId],
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      call(
        api.GET('/api/v1/courses/{course_id}/materials', {
          params: { path: { course_id: courseId }, query: { limit: PAGE, offset: pageParam } },
        }),
      ),
    getNextPageParam: (last, all) => (all.length * PAGE < last.total ? all.length * PAGE : undefined),
    // Ask again while something is being read.
    refetchInterval: ({ state }) =>
      state.data?.pages.some(
        (p) => p.items.some((m) => working(m.status)) || p.archives.some((a) => working(a.status)),
      )
        ? 2000
        : false,
  })

export const useMaterial = (id: string) =>
  useQuery({
    queryKey: ['material', id],
    queryFn: () =>
      call(api.GET('/api/v1/materials/{material_id}', { params: { path: { material_id: id } } })),
    refetchInterval: ({ state }) => (state.data && working(state.data.status) ? 2000 : false),
  })

export const usePage = (id: string, number: number, enabled: boolean) =>
  useQuery({
    queryKey: ['material', id, 'page', number],
    enabled,
    // The picture link inside works for five minutes.
    staleTime: 4 * 60_000,
    queryFn: () =>
      call(
        api.GET('/api/v1/materials/{material_id}/pages/{number}', {
          params: { path: { material_id: id, number } },
        }),
      ),
  })

export const useSearch = (courseId: string, q: string) =>
  useQuery({
    queryKey: ['search', courseId, q],
    enabled: q.length >= 2,
    placeholderData: keepPreviousData,
    queryFn: () =>
      call(
        api.GET('/api/v1/courses/{course_id}/search', {
          params: { path: { course_id: courseId }, query: { q } },
        }),
      ),
  })

/** Anything that changes documents also changes the library, the viewer and search. */
function useChange<Input, Output>(change: (input: Input) => Promise<Output>, onDone?: () => void) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: change,
    onSuccess: async () => {
      onDone?.()
      await Promise.all(
        ['materials', 'material', 'search'].map((key) => queries.invalidateQueries({ queryKey: [key] })),
      )
    },
  })
}

/** Files go as a form. The generated type says "string" for a file, so it is replaced here. */
const asForm = (form: FormData) => ({ body: form as never, bodySerializer: () => form })

export const useUpload = (courseId: string, onDone: () => void) =>
  useChange(({ files, category }: { files: PickedFile[]; category: Category | '' }) => {
    const form = new FormData()
    for (const { file, path } of files) {
      form.append('files', file)
      form.append('paths', path)
    }
    if (category) form.append('category', category)
    return call(
      api.POST('/api/v1/courses/{course_id}/uploads', {
        params: { path: { course_id: courseId } },
        ...asForm(form),
      }),
    )
  }, onDone)

const at = (id: string) => ({ params: { path: { material_id: id } } })

export const useReplace = () =>
  useChange(({ id, file }: { id: string; file: File }) => {
    const form = new FormData()
    form.append('file', file)
    return call(api.PUT('/api/v1/materials/{material_id}/file', { ...at(id), ...asForm(form) }))
  })

export const useRetry = () =>
  useChange((id: string) => call(api.POST('/api/v1/materials/{material_id}/retry', at(id))))

export const useSetCategory = () =>
  useChange(({ id, category }: { id: string; category: Category }) =>
    call(api.PATCH('/api/v1/materials/{material_id}', { ...at(id), body: { category } })),
  )

export const useDeleteMaterial = (onDone: () => void) =>
  useChange(
    (id: string) => call(api.DELETE('/api/v1/materials/{material_id}', at(id))),
    onDone,
  )

export const useReviewPage = (id: string, number: number, onDone: () => void) =>
  useChange(
    (text: string | undefined) =>
      call(
        api.PATCH('/api/v1/materials/{material_id}/pages/{number}', {
          params: { path: { material_id: id, number } },
          body: { text },
        }),
      ),
    onDone,
  )

export const useOpenOriginal = () =>
  useMutation({
    mutationFn: async (id: string) => {
      // Opened during the click, because browsers block a window that opens later.
      const tab = window.open('', '_blank')
      try {
        const { url } = await call(api.POST('/api/v1/materials/{material_id}/link', at(id)))
        if (tab) {
          tab.opener = null
          tab.location.href = url
        } else window.location.href = url
      } catch (error) {
        tab?.close()
        throw error
      }
    },
  })
