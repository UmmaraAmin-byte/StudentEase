import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, call, type Course, type ExamFormat } from '../../lib/api'
import { readAll } from '../semesters/queries'

export const useCourses = () =>
  useQuery({
    queryKey: ['courses'],
    queryFn: () => readAll((query) => call(api.GET('/api/v1/courses', { params: { query } }))),
  })

export const useCourse = (id: string) =>
  useQuery({
    queryKey: ['courses', id],
    queryFn: () => call(api.GET('/api/v1/courses/{course_id}', { params: { path: { course_id: id } } })),
  })

export type CourseValues = {
  semester_id: string
  title: string
  code: string | null
  exam_at: string | null
  exam_format: ExamFormat | null
  target_grade: number | null
}

export function useSaveCourse(id: string | undefined, onSaved: (course: Course) => void) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: (body: CourseValues) =>
      id
        ? call(api.PATCH('/api/v1/courses/{course_id}', { params: { path: { course_id: id } }, body }))
        : call(api.POST('/api/v1/courses', { body })),
    onSuccess: async (course) => {
      await queries.invalidateQueries({ queryKey: ['courses'] })
      onSaved(course)
    },
  })
}

export function useDeleteCourse(onDeleted: () => void) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: (id: string) =>
      call(api.DELETE('/api/v1/courses/{course_id}', { params: { path: { course_id: id } } })),
    onSuccess: (_, id) => {
      // Leave the page first, so it does not ask for a course that is gone.
      onDeleted()
      queries.removeQueries({ queryKey: ['courses', id] })
      return queries.invalidateQueries({ queryKey: ['courses'], exact: true })
    },
  })
}
