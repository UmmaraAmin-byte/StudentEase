import { useQueries } from '@tanstack/react-query'

import type { Band, Course, CourseMarks, Grading } from '../../lib/api'
import { useCourses } from '../courses/queries'
import { useAllReadiness } from '../progress/queries'
import { testsOf } from '../tests/queries'
import { estimator, guessOf } from './estimates'
import { lowestTotal, pieces, result } from './grades'
import { examOf, useAllMarks, useGrading } from './queries'

export type CourseGrade = {
  course: Course
  marks: CourseMarks
  credits: number
  /** Null while there is neither a mark nor a final grade, so the course is not counted. */
  band: Band | null
  total: number | null // null for a final grade
}

export function gradeOf(marks: CourseMarks, rules: Grading, estimate: Parameters<typeof guessOf>[0]) {
  const final = rules.bands.find((b) => b.letter === marks.final_grade)
  if (final) return { band: final, total: null }
  const all = pieces(marks)
  if (all.every((p) => p.percent == null)) return { band: null, total: null }
  const { band, total } = result(all, guessOf(estimate), rules)
  return { band, total }
}

/** The grade of every course, by the same estimates as on its own page. */
export function useCourseGrades() {
  const courses = useCourses()
  const marks = useAllMarks()
  const rules = useGrading()
  const readiness = useAllReadiness()
  const started = marks.data?.filter((m) => !m.final_grade && m.saved) ?? []
  const tests = useQueries({ queries: started.map((m) => testsOf(m.course_id)) })
  const exams = useQueries({ queries: started.map((m) => examOf(m.course_id)) })
  const queries = [courses, marks, rules, readiness, ...tests, ...exams]
  const failed = queries.find((q) => q.error)
  const retry = () => queries.forEach((q) => q.error && q.refetch())
  const waiting = tests.some((t) => !t.data) || exams.some((e) => e.data === undefined)
  if (failed?.error || !courses.data || !marks.data || !rules.data || !readiness.data || waiting)
    return { error: failed?.error ?? null, retry, rules: null, grades: null }
  const grades = courses.data.flatMap((course): CourseGrade[] => {
    const row = marks.data.find((m) => m.course_id === course.id)
    if (!row) return []
    const place = started.indexOf(row)
    const own = tests[place]?.data ?? []
    const score = readiness.data.find((r) => r.course_id === course.id)?.score ?? null
    const estimate = estimator(pieces(row), own, score, exams[place]?.data?.mark)
    return [{ course, marks: row, credits: row.theory_credits + row.lab_credits, ...gradeOf(row, rules.data, estimate) }]
  })
  return { error: null, retry, rules: rules.data, grades }
}

export const counted = (grades: CourseGrade[]) =>
  grades.flatMap((g) => (g.band ? [{ credits: g.credits, points: g.band.points }] : []))

/** What the next better grade costs in marks, and what it adds to the GPA of the semester. */
export function nextSteps(semester: CourseGrade[], rules: Grading) {
  const credits = counted(semester).reduce((n, c) => n + c.credits, 0)
  return semester
    .flatMap((g) => {
      const at = rules.bands.findIndex((b) => b === g.band)
      if (at < 1 || g.total == null) return []
      const better = rules.bands[at - 1]
      const marks = lowestTotal(better, rules) - g.total
      const gain = (g.credits * (better.points - g.band!.points)) / credits
      // A failed half needs more than marks in total.
      return marks > 0 && gain > 0 ? [{ ...g, better, missing: marks, gain }] : []
    })
    .sort((a, b) => b.gain / b.missing - a.gain / a.missing)
}
