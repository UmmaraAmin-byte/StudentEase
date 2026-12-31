import type { FormEvent } from 'react'
import { Link, useParams } from 'react-router'

import { Button, buttonClass } from '../../components/ui/button'
import { TextArea } from '../../components/ui/field'
import { FormError, LoadError, Loading } from '../../components/ui/states'
import type { RunDetail } from '../../lib/api'
import { cn } from '../../lib/cn'
import { formText } from '../../lib/form'
import { agentNames, callNames, runNames, toolNames } from './names'
import { isOver, isWorking, useMoveRun, useRun } from './queries'

export function RunPage() {
  const { courseId = '', runId = '' } = useParams()
  const run = useRun(runId)
  if (run.error) return <LoadError error={run.error} onRetry={() => run.refetch()} />
  if (!run.data) return <Loading label="Loading the steps…" />
  return (
    <>
      <Link to={`/courses/${courseId}/agents`} className="font-semibold text-brand underline">
        All goals
      </Link>
      <h1 className="mt-3 max-w-3xl text-3xl font-extrabold tracking-tight wrap-anywhere">{run.data.goal}</h1>
      <p role="status" className="mt-2 text-lg font-semibold">
        {runNames[run.data.status]}
        {isWorking(run.data) && '…'}
      </p>
      <Now run={run.data} />
      <Steps run={run.data} />
    </>
  )
}

/** What the student can do now, and the result. */
function Now({ run }: { run: RunDetail }) {
  const move = useMoveRun(run)
  function answer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    move.mutate({ kind: 'reply', text: formText(new FormData(event.currentTarget), 'text') })
  }
  return (
    <div className="mt-4 max-w-3xl space-y-5">
      <FormError error={move.error} />
      {run.note && <p>{run.note}</p>}
      {run.status === 'waiting_student' && (
        <form onSubmit={answer} className="space-y-4 rounded-2xl border-2 border-brand bg-surface p-5">
          <TextArea label={run.question ?? 'Question'} name="text" required maxLength={1000} />
          <Button type="submit" busy={move.isPending}>
            Send answer
          </Button>
        </form>
      )}
      {run.approval && (
        <div className="rounded-2xl border-2 border-brand bg-surface p-5">
          <p className="mb-4">A study plan is ready. Look at it, change it if you like, and then decide.</p>
          <Link to={`/courses/${run.course_id}/plan`} className={buttonClass()}>
            See the proposed plan
          </Link>
        </div>
      )}
      {run.outcome.length > 0 && !isWorking(run) && !run.approval && (
        <section className="rounded-2xl border border-line bg-surface p-5">
          <h2 className="text-xl font-bold">What happened</h2>
          <ul className="mt-2 space-y-2">
            {run.outcome.map((line, i) => (
              <li key={i} className="wrap-anywhere">
                {line.status !== 'done' && <strong className="text-danger">{callNames[line.status]}: </strong>}
                {line.text}
              </li>
            ))}
          </ul>
        </section>
      )}
      <div className="flex flex-wrap gap-3">
        {(run.status === 'stopped' || run.status === 'failed') && (
          <Button busy={move.isPending} onClick={() => move.mutate({ kind: 'resume' })}>
            Continue
          </Button>
        )}
        {!isOver(run) && (
          <Button variant="secondary" busy={move.isPending} onClick={() => move.mutate({ kind: 'cancel' })}>
            Cancel this goal
          </Button>
        )}
      </div>
    </div>
  )
}

function Steps({ run }: { run: RunDetail }) {
  if (run.calls.length === 0) return null
  return (
    <section className="mt-10 max-w-3xl">
      <h2 className="mb-3 text-2xl font-bold">Steps</h2>
      <ol className="divide-y divide-line rounded-2xl border border-line bg-surface">
        {run.calls.map((call) => (
          <li key={call.id} className="px-4 py-3">
            <div className="flex flex-wrap items-baseline gap-x-3">
              <span className="font-semibold">{toolNames[call.tool] ?? call.tool}</span>
              <span className="text-sm text-muted">{agentNames[call.agent] ?? call.agent}</span>
              <span
                className={cn(
                  'ml-auto text-sm font-semibold',
                  (call.status === 'failed' || call.status === 'refused') && 'text-danger',
                )}
              >
                {call.status === 'running' && run.status === 'waiting_approval'
                  ? 'Waits for you'
                  : callNames[call.status]}
              </span>
            </div>
            <p className="text-muted wrap-anywhere">Why: {call.reason}</p>
            {call.summary && <p className="mt-1 wrap-anywhere">{call.summary}</p>}
            {call.attempts > 1 && <p className="mt-1 text-sm text-muted">Tried {call.attempts} times</p>}
          </li>
        ))}
      </ol>
    </section>
  )
}
