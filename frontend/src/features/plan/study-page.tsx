import { Link, useNavigate, useParams } from 'react-router'

import { NeedsAi } from '../../components/ai-notice'
import { Button, buttonClass } from '../../components/ui/button'
import { FormError, LoadError, Loading } from '../../components/ui/states'
import type { Study } from '../../lib/api'
import { useCreateTest } from '../tests/queries'
import { useChangeTask, useStudy } from './queries'
import { startNames, taskName, taskPage } from './tasks'

const QUESTIONS = 5

/** One task of the study plan: what to read, questions to answer, and what comes next. */
export function StudyPage() {
  const { courseId = '', taskId = '' } = useParams()
  const study = useStudy(taskId)
  if (study.error) return <LoadError error={study.error} onRetry={() => study.refetch()} />
  if (!study.data) return <Loading label="Opening the task…" />
  const { task, passages, learn_first: before } = study.data
  const reading = task.activity === 'read'
  const open = task.status === 'todo'
  const quiz = task.topic_id && passages.length > 0 && (
    <Questions courseId={courseId} topicId={task.topic_id} reading={reading} />
  )
  const texts = <Passages courseId={courseId} passages={passages} />

  return (
    <div className="max-w-prose">
      <Link to={`/courses/${courseId}/plan`} className="font-semibold text-brand underline">
        Back to your plan
      </Link>
      <h1 className="mt-3 text-4xl font-extrabold tracking-tight wrap-anywhere">{taskName(task)}</h1>
      <p className="mt-2 text-muted">
        {task.minutes} minutes. {task.evidence}
      </p>
      {task.advice && <p className="mt-2 wrap-anywhere">Tip: {task.advice}</p>}
      {before.length > 0 && (
        <p className="mt-2 wrap-anywhere">It builds on: {before.map((t) => t.name).join(', ')}.</p>
      )}

      {passages.length === 0 ? (
        <p className="mt-8">
          Your documents do not explain this topic. Read about it in your textbook, or{' '}
          <Link to={`/courses/${courseId}`} className="font-semibold text-brand underline">
            upload something that covers it
          </Link>{' '}
          and refresh the topic map.
        </p>
      ) : reading ? (
        <>
          <section className="mt-8" aria-labelledby="read">
            <h2 id="read" className="text-2xl font-bold">
              Read this
            </h2>
            {texts}
          </section>
          {quiz}
        </>
      ) : (
        <>
          {quiz}
          <details className="mt-8">
            <summary className="min-h-11 cursor-pointer font-semibold text-brand">
              Look at your documents first
            </summary>
            {texts}
          </details>
        </>
      )}
      <Finish study={study.data} open={open} />
    </div>
  )
}

function Passages({ courseId, passages }: { courseId: string; passages: Study['passages'] }) {
  return passages.map((p, i) => (
    <article key={i} className="mt-4 rounded-2xl border border-line bg-surface p-5 wrap-anywhere">
      <h3 className="text-lg font-bold">{p.heading || p.concept}</h3>
      <p className="mt-2 whitespace-pre-line">{p.text}</p>
      <Link
        to={`/courses/${courseId}/materials/${p.material_id}?page=${p.page_no}`}
        className="mt-3 inline-block text-sm font-semibold text-brand underline"
      >
        {p.material_name}, {p.page_label}
      </Link>
    </article>
  ))
}

function Questions({ courseId, topicId, reading }: { courseId: string; topicId: string; reading: boolean }) {
  const navigate = useNavigate()
  const create = useCreateTest(courseId, (id) => navigate(`/courses/${courseId}/tests/${id}`))
  return (
    <section className="mt-8" aria-labelledby="questions">
      <h2 id="questions" className="text-2xl font-bold">
        {reading ? 'Check yourself' : 'Answer questions'}
      </h2>
      <NeedsAi what="making questions">
        <p className="mt-1 mb-4">
          {QUESTIONS} questions on this topic only. You see after each one if you were right and why.
          {!reading && ' Three answers are enough to tick this task.'}
        </p>
        <FormError error={create.error} />
        <div className="flex flex-wrap gap-3">
          <Button
            busy={create.isPending}
            variant={reading ? 'secondary' : 'primary'}
            onClick={() =>
              create.mutate({
                mode: 'quiz',
                types: ['mcq'],
                topic_ids: [topicId],
                level: null,
                question_count: QUESTIONS,
                minutes: null,
              })
            }
          >
            Prepare {QUESTIONS} questions
          </Button>
          <Link to={`/courses/${courseId}/assistant?topic=${topicId}`} className={buttonClass('secondary')}>
            Ask about this topic
          </Link>
        </div>
      </NeedsAi>
    </section>
  )
}

function Finish({ study, open }: { study: Study; open: boolean }) {
  const change = useChangeTask()
  const { task, next, course_id: courseId } = study
  return (
    <section className="mt-10 border-t border-line pt-6" aria-label="Finish">
      <FormError error={change.error} />
      {open ? (
        <Button busy={change.isPending} onClick={() => change.mutate({ id: task.id, status: 'done' })}>
          I am done with this task
        </Button>
      ) : (
        <div role="status">
          <p className="font-semibold">{task.status === 'skipped' ? 'You skipped this task.' : 'This task is done.'}</p>
          {!next && <p>Nothing else is planned for today.</p>}
        </div>
      )}
      {!open && next && (
        <p className="mt-3">
          <Link
            to={taskPage(courseId, next)}
            aria-label={`Next, ${startNames[next.activity].toLowerCase()}: ${taskName(next)}`}
            className={buttonClass()}
          >
            Next, {startNames[next.activity].toLowerCase()}: {next.topic ?? 'whole course'}
          </Link>
        </p>
      )}
    </section>
  )
}
