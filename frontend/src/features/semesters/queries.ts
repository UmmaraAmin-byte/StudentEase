import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, call } from '../../lib/api'

const PAGE = 100

/** Reads every page, so nothing is left out silently. */
export async function readAll<T>(
  read: (query: { limit: number; offset: number }) => Promise<{ items: T[]; total: number }>,
): Promise<T[]> {
  const items: T[] = []
  for (;;) {
    const page = await read({ limit: PAGE, offset: items.length })
    items.push(...page.items)
    if (items.length >= page.total || page.items.length === 0) return items
  }
}

export const useSemesters = () =>
  useQuery({
    queryKey: ['semesters'],
    queryFn: () => readAll((query) => call(api.GET('/api/v1/semesters', { params: { query } }))),
  })

export type SemesterValues = { name: string; starts_on: string; ends_on: string }

export function useSaveSemester(id: string | undefined, onSaved: () => void) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: (body: SemesterValues) =>
      id
        ? call(api.PATCH('/api/v1/semesters/{semester_id}', { params: { path: { semester_id: id } }, body }))
        : call(api.POST('/api/v1/semesters', { body })),
    onSuccess: async () => {
      await queries.invalidateQueries({ queryKey: ['semesters'] })
      onSaved()
    },
  })
}

export function useDeleteSemester(onDeleted: () => void) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: (id: string) =>
      call(api.DELETE('/api/v1/semesters/{semester_id}', { params: { path: { semester_id: id } } })),
    onSuccess: async () => {
      await queries.invalidateQueries()
      onDeleted()
    },
  })
}
