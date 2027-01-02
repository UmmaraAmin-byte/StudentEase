import { useEffect } from 'react'
import { Link, useParams } from 'react-router'

import { Button, buttonClass } from '../../components/ui/button'
import { Empty, LoadError, Loading } from '../../components/ui/states'
import { useCourse } from '../courses/queries'
import { LastWeek } from './last-week'
import { MasteryList } from './mastery-list'
import { NextTasks, PastTests } from './next-and-past'
import { useMastery, useReadiness } from './queries'
import { ReadinessReport } from './readiness'

export function ProgressPage() {
  const { courseId = '' } = useParams()
  const course = useCourse(courseId)
  const mastery = useMastery(courseId)
  const readiness = useReadiness(courseId)
  const outdated = mastery.data?.outdated
  const { refetch } = readiness
  // The score is saved together with the new estimates.
  useEffect(() => {
    if (outdated === false) void refetch()
  }, [outdated, refetch])
  const error = course.error ?? mastery.error ?? readiness.error
  if (error)
    return (
      <LoadError error={error} onRetry={() => [course, mastery, readiness].forEach((q) => q.error && q.refetch())} />
    )
  if (!course.data || !mastery.data || readiness.data === undefined) return <Loading label="Loading your progress…" />
  const answered = mastery.data.topics.some((t) => t.now)

  return (
    <>
      <Link to={`/courses/${courseId}`} className="font-semibold text-brand underline wrap-anywhere">
        Back to {course.data.title}
      </Link>
      <div className="mt-3 mb-8 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-4xl font-extrabold tracking-tight wrap-anywhere">
          Progress<span className="hidden print:inline">: {course.data.title}</span>
        </h1>
        {answered && (
          <Button variant="secondary" className="print:hidden" onClick={() => window.print()}>
            Print or save as PDF
          </Button>
        )}
      </div>
      {mastery.data.outdated && (
        <p role="status" className="mb-6">
          Your newest answers are not in these estimates yet. They are added in the background.
        </p>
      )}
      {mastery.data.topics.length === 0 ? (
        <Empty title="No topics yet">
          <p className="mb-5">Progress is measured by topic. Build the topic map first.</p>
          <Link to={`/courses/${courseId}/topics`} className={buttonClass()}>
            Go to topics
          </Link>
        </Empty>
      ) : !answered && !mastery.data.outdated ? (
        <Empty title="No answers yet">
          <p className="mb-5">Take a diagnostic test to see where you stand.</p>
          <Link to={`/courses/${courseId}/tests`} className={buttonClass()}>
            Go to practice tests
          </Link>
        </Empty>
      ) : (
        <>
          <LastWeek topics={mastery.data.topics} />
          {readiness.data && <ReadinessReport readiness={readiness.data} />}
          <MasteryList courseId={courseId} mastery={mastery.data} />
          <NextTasks courseId={courseId} />
          <PastTests courseId={courseId} />
        </>
      )}
      {mastery.data.model && (
        <p className="mt-10 max-w-prose text-sm text-muted">
          Estimated by the model “{mastery.data.model}”.{' '}
          {mastery.data.model.includes('-plus-')
            ? 'It learned from the public practice answers of school students, and then from students of this app who allowed it. Treat its estimates as a guide and not as a mark.'
            : 'It learned from the public practice answers of school students. In a test with students of one university course, its estimates were about 9 points too high on average, so treat them as a guide and not as a mark.'}{' '}
          <Link to="/model" className="font-semibold text-brand underline">
            See how it learns
          </Link>
        </p>
      )}
    </>
  )
}
