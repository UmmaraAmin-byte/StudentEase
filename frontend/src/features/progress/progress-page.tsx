import { Link, useParams } from 'react-router'

import { buttonClass } from '../../components/ui/button'
import { Empty, LoadError, Loading } from '../../components/ui/states'
import { useCourse } from '../courses/queries'
import { MasteryList } from './mastery-list'
import { useMastery } from './queries'

export function ProgressPage() {
  const { courseId = '' } = useParams()
  const course = useCourse(courseId)
  const mastery = useMastery(courseId)
  const error = course.error ?? mastery.error
  if (error) return <LoadError error={error} onRetry={() => (course.error ? course : mastery).refetch()} />
  if (!course.data || !mastery.data) return <Loading label="Loading your progress…" />
  const answered = mastery.data.topics.some((t) => t.now)

  return (
    <>
      <Link to={`/courses/${courseId}`} className="font-semibold text-brand underline wrap-anywhere">
        Back to {course.data.title}
      </Link>
      <h1 className="mt-3 mb-8 text-4xl font-extrabold tracking-tight">Progress</h1>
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
        <MasteryList courseId={courseId} mastery={mastery.data} />
      )}
      {mastery.data.model && (
        <p className="mt-10 max-w-prose text-sm text-muted">
          Estimated by the model “{mastery.data.model}”, which learned from public practice answers of
          other students. It knows only your answers, so treat it as a guide and not as a mark.
        </p>
      )}
    </>
  )
}
