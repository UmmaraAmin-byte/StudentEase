import { Link, useParams } from 'react-router'

import { Button, buttonClass } from '../../components/ui/button'
import { Empty, LoadError, Loading } from '../../components/ui/states'
import { formatExam } from '../../lib/dates'
import { useCourse } from '../courses/queries'
import { useMastery } from '../progress/queries'
import { useTopicMap } from '../topics/queries'
import { useMistakes } from './queries'
import { sheetTopics } from './sheet'

/** A few pages to print: what matters most, in the words of the student's own notes. */
export function SheetPage() {
  const { courseId = '' } = useParams()
  const course = useCourse(courseId)
  const map = useTopicMap(courseId)
  const mastery = useMastery(courseId)
  const mistakes = useMistakes(courseId)
  const all = [course, map, mastery, mistakes]
  const error = all.find((q) => q.error)?.error
  if (error) return <LoadError error={error} onRetry={() => all.forEach((q) => q.error && q.refetch())} />
  if (!course.data || !map.data || !mastery.data || !mistakes.data)
    return <Loading label="Putting your sheet together…" />
  const topics = sheetTopics(map.data.topics, mastery.data.topics, mistakes.data)

  return (
    <div className="max-w-3xl">
      <Link to={`/courses/${courseId}`} className="font-semibold text-brand underline wrap-anywhere print:hidden">
        Back to {course.data.title}
      </Link>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-4xl font-extrabold tracking-tight wrap-anywhere">
          Revision sheet<span className="hidden print:inline">: {course.data.title}</span>
        </h1>
        {topics.length > 0 && (
          <Button className="print:hidden" onClick={() => window.print()}>
            Print or save as PDF
          </Button>
        )}
      </div>
      {course.data.exam_at && <p className="mt-1">Exam: {formatExam(course.data.exam_at)}</p>}
      {topics.length === 0 ? (
        <div className="mt-8">
          <Empty title="Nothing to put on the sheet yet">
            <p className="mb-5">It uses the topics of your course and the sentences that explain them.</p>
            <Link to={`/courses/${courseId}/topics`} className={buttonClass()}>
              Build the topic map
            </Link>
          </Empty>
        </div>
      ) : (
        <>
          <p className="mt-2 text-muted print:hidden">
            The {topics.length} topics that need you most, weakest first. Every sentence is copied from your own
            documents. It changes as you answer more questions.
          </p>
          {topics.map((t) => (
            <section key={t.id} className="mt-8 break-inside-avoid">
              <h2 className="text-xl font-bold wrap-anywhere">
                {t.name}
                {t.percent !== null && <span className="ml-2 font-sans text-sm font-normal text-muted">{t.percent}% likely right</span>}
              </h2>
              <ul className="mt-2 list-disc space-y-2 pl-5">
                {t.sentences.map((s) => (
                  <li key={s.quote} className="wrap-anywhere">
                    <strong>{s.concept}:</strong> {s.quote}{' '}
                    <span className="text-sm text-muted">
                      ({s.material_name}, {s.page_label})
                    </span>
                  </li>
                ))}
              </ul>
              {t.mistakes.length > 0 && (
                <div className="mt-3 border-l-4 border-mark pl-3">
                  <h3 className="font-sans font-semibold">You got this wrong</h3>
                  {t.mistakes.map((m) => (
                    <p key={m.question_id} className="mt-1 whitespace-pre-line wrap-anywhere">
                      {m.front} <strong>{{ true: 'True', false: 'False' }[m.answer] ?? m.answer}</strong>
                    </p>
                  ))}
                </div>
              )}
            </section>
          ))}
        </>
      )}
    </div>
  )
}
