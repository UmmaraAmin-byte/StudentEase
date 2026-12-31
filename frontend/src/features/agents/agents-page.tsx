import type { FormEvent } from 'react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'

import { NeedsAi } from '../../components/ai-notice'
import { Button } from '../../components/ui/button'
import { TextArea } from '../../components/ui/field'
import { fieldErrors, FormError, LoadError, Loading } from '../../components/ui/states'
import { formatShortDay } from '../../lib/dates'
import { useCourse } from '../courses/queries'
import { runNames } from './names'
import { useRuns, useStartRun } from './queries'

const examples = [
  'Make a study plan for my exam',
  'Find my weakest topics and prepare a quiz on them',
  'Check if I am on track for the exam',
]

export function AgentsPage() {
  const { courseId = '' } = useParams()
  const navigate = useNavigate()
  const course = useCourse(courseId)
  const runs = useRuns(courseId)
  const start = useStartRun(courseId, (run) => navigate(`/courses/${courseId}/agents/${run.id}`))
  const [goal, setGoal] = useState('')
  const error = course.error ?? runs.error
  if (error) return <LoadError error={error} onRetry={() => (course.error ? course : runs).refetch()} />
  if (!course.data || !runs.data) return <Loading label="Loading the agents…" />

  function submit(event: FormEvent) {
    event.preventDefault()
    start.mutate(goal)
  }

  return (
    <>
      <Link to={`/courses/${courseId}`} className="font-semibold text-brand underline wrap-anywhere">
        Back to {course.data.title}
      </Link>
      <h1 className="mt-3 text-4xl font-extrabold tracking-tight">AI agents</h1>
      <p className="mt-2 max-w-prose text-muted">
        Say what you want to reach. Six agents share the work, and you see each step. A new or much
        changed study plan starts only after you approve it.
      </p>
      <NeedsAi what="the agents">
        <form onSubmit={submit} className="mt-6 max-w-2xl space-y-4 rounded-2xl border border-line bg-surface p-6">
          <FormError error={start.error} />
          <TextArea
            label="Your goal"
            name="goal"
            value={goal}
            onChange={(e) => setGoal(e.target.value)}
            required
            maxLength={600}
            error={fieldErrors(start.error).goal}
          />
          <div className="flex flex-wrap gap-2">
            {examples.map((text) => (
              <Button key={text} variant="secondary" className="text-left text-sm" onClick={() => setGoal(text)}>
                {text}
              </Button>
            ))}
          </div>
          <Button type="submit" busy={start.isPending}>
            Start
          </Button>
        </form>
      </NeedsAi>
      {runs.data.length > 0 && (
        <section className="mt-10">
          <h2 className="mb-3 text-2xl font-bold">Earlier goals</h2>
          <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
            {runs.data.map((run) => (
              <li key={run.id}>
                <Link
                  to={`/courses/${courseId}/agents/${run.id}`}
                  className="flex min-h-14 flex-wrap items-center gap-x-4 px-4 py-2 hover:bg-page"
                >
                  <span className="min-w-48 flex-1 font-semibold wrap-anywhere">{run.goal}</span>
                  <span className="text-sm text-muted">{formatShortDay(run.created_at)}</span>
                  <span className="text-sm font-semibold">{runNames[run.status]}</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  )
}
