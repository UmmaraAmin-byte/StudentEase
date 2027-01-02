import { Link } from 'react-router'

import { useMe } from '../../app/session'
import { buttonClass } from '../../components/ui/button'
import { Empty, LoadError, Loading } from '../../components/ui/states'
import type { Course } from '../../lib/api'
import { cn } from '../../lib/cn'
import { countdown, daysUntil, formatExam } from '../../lib/dates'
import { formatNames } from '../courses/course-form'
import { useCourses } from '../courses/queries'
import { FirstSteps } from '../courses/steps'
import { AssignmentsDue } from './assignments-due'
import { CardsDue } from './cards-due'
import { GradeGlance } from './grade-glance'
import { ReadinessList } from './readiness-list'
import { Today } from './today'

type Exam = { course: Course; days: number }

/** Exams placed to scale between today and the last one. The list below names each of them. */
function ExamLine({ exams }: { exams: Exam[] }) {
  const last = Math.max(exams.at(-1)!.days, 7)
  return (
    <div aria-hidden className="relative mx-2 mt-10 mb-8 h-12">
      <div className="absolute inset-x-0 top-3 h-1 rounded-full bg-line" />
      <span className="absolute top-7 left-0 text-sm text-muted">Today</span>
      <span className="absolute top-7 right-0 text-sm text-muted">{countdown(last)}</span>
      {exams.map(({ course, days }, i) => (
        <span
          key={course.id}
          style={{ left: `${(days / last) * 100}%` }}
          className={cn(
            'absolute top-1 size-5 -translate-x-1/2 rounded-full border-3 border-surface bg-brand',
            i === 0 && 'z-1 bg-mark ring-2 ring-ink',
          )}
        />
      ))}
    </div>
  )
}

export function DashboardPage() {
  const me = useMe()
  const courses = useCourses()
  if (courses.error) return <LoadError error={courses.error} onRetry={() => courses.refetch()} />
  if (!courses.data) return <Loading label="Loading your courses…" />

  const now = Date.now()
  const exams = courses.data.flatMap((course) =>
    course.exam_at && Date.parse(course.exam_at) >= now ? [{ course, days: daysUntil(course.exam_at) }] : [],
  )
  const undated = courses.data.filter((c) => !c.exam_at)
  const next = exams[0]

  return (
    <>
      <p className="text-muted">{me.data ? `Hello, ${me.data.full_name}` : '\u00a0'}</p>
      <h1 className="mt-1 max-w-4xl text-4xl font-extrabold tracking-tight wrap-anywhere sm:text-5xl">
        {next ? (
          <>
            {next.course.title}: <span className="marked">{countdown(next.days).toLowerCase()}</span>
          </>
        ) : (
          'No upcoming exams'
        )}
      </h1>

      {courses.data.length === 0 && (
        <div className="mt-8">
          <Empty title="Add your first course">
            <p className="mb-5">Create a semester, then add its courses and exam dates.</p>
            <Link to="/semesters" className={buttonClass()}>
              Go to semesters
            </Link>
          </Empty>
        </div>
      )}

      <div className="lg:flex lg:items-start lg:gap-10">
        {/* On a wide screen the work of today stands left, and the overview right. */}
        <div className="peer min-w-0 flex-1 empty:hidden">
          {courses.data.length > 0 && <FirstSteps courseId={(next?.course ?? courses.data[0]).id} />}
          <Today />
          <AssignmentsDue />
          <CardsDue />
        </div>
        <div className="min-w-0 lg:w-88 lg:peer-empty:w-full">
          {exams.length > 0 && (
            <section aria-labelledby="exams" className="mt-10 rounded-2xl border border-line bg-surface">
              <div className="px-5 pt-5">
                <h2 id="exams" className="text-xl font-bold">
                  Upcoming exams
                </h2>
                <ExamLine exams={exams} />
              </div>
              <ol className="divide-y divide-line border-t border-line">
                {exams.map(({ course, days }) => (
                  <li key={course.id}>
                    <Link
                      to={`/courses/${course.id}`}
                      className="grid gap-x-6 px-5 py-4 last:rounded-b-2xl hover:bg-page sm:grid-cols-[1fr_auto]"
                    >
                      <span className="font-semibold wrap-anywhere">{course.title}</span>
                      <span className="order-last text-sm text-muted sm:col-span-2">
                        {formatExam(course.exam_at!)}
                        {course.exam_format && `, ${formatNames[course.exam_format].toLowerCase()}`}
                      </span>
                      <span className="font-semibold sm:text-right">{countdown(days)}</span>
                    </Link>
                  </li>
                ))}
              </ol>
            </section>
          )}

          <GradeGlance />
          <ReadinessList />

          {undated.length > 0 && (
            <section aria-labelledby="undated" className="mt-10">
              <h2 id="undated" className="text-xl font-bold">
                Courses without an exam date
              </h2>
              <ul className="mt-3 flex flex-wrap gap-3">
                {undated.map((course) => (
                  <li key={course.id}>
                    <Link to={`/courses/${course.id}`} className={buttonClass('secondary')}>
                      {course.title}
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </div>
    </>
  )
}
