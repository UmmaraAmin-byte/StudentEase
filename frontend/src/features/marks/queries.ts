import { queryOptions, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, call, type CourseMarks, type Grading } from '../../lib/api'

export const useGrading = () =>
  useQuery({ queryKey: ['marks', 'rules'], queryFn: () => call(api.GET('/api/v1/me/grading')) })

export const useAllMarks = () =>
  useQuery({ queryKey: ['marks', 'all'], queryFn: () => call(api.GET('/api/v1/me/marks')) })

const at = (id: string) => ({ params: { path: { course_id: id } } })

export const useMarks = (courseId: string) =>
  useQuery({
    queryKey: ['marks', 'course', courseId],
    queryFn: () => call(api.GET('/api/v1/courses/{course_id}/marks', at(courseId))),
  })

export const examOf = (courseId: string) =>
  queryOptions({
    queryKey: ['marks', 'exam', courseId],
    queryFn: () => call(api.GET('/api/v1/courses/{course_id}/exam-prediction', at(courseId))),
  })

export const useExamPrediction = (courseId: string) => useQuery(examOf(courseId))

export function useSaveMarks(onSaved: (marks: CourseMarks) => void = () => {}) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: ({ course_id, theory_credits, lab_credits, lab_share, parts, target, final_grade }: CourseMarks) =>
      call(
        api.PUT('/api/v1/courses/{course_id}/marks', {
          ...at(course_id),
          body: { theory_credits, lab_credits, lab_share, parts, target, final_grade },
        }),
      ),
    onSuccess: async (marks) => {
      queries.setQueryData(['marks', 'course', marks.course_id], marks)
      await Promise.all(
        ['all', 'exam'].map((part) => queries.invalidateQueries({ queryKey: ['marks', part] })),
      )
      onSaved(marks)
    },
  })
}

export function useSaveGrading(onSaved: () => void) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: ({ name, bands, rounds, passes_apart, parts, earlier, degree_credits, target_cgpa }: Grading) =>
      call(
        api.PUT('/api/v1/me/grading', {
          body: { name, bands, rounds, passes_apart, parts, earlier, degree_credits, target_cgpa },
        }),
      ),
    onSuccess: async () => {
      await queries.invalidateQueries({ queryKey: ['marks'] })
      onSaved()
    },
  })
}
