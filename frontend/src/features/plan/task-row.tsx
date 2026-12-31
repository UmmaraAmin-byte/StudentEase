import type { ReactNode } from 'react'
import { useState } from 'react'
import { Link } from 'react-router'

import { Button, buttonClass } from '../../components/ui/button'
import { TextField } from '../../components/ui/field'
import { fieldErrors, FormError } from '../../components/ui/states'
import type { StudyTask } from '../../lib/api'
import { cn } from '../../lib/cn'
import { formatShortDay } from '../../lib/dates'
import { useChangeTask } from './queries'
import { taskName } from './tasks'

type Props = {
  task: StudyTask
  courseId: string
  /** A proposal can be changed, but nothing in it can be done yet. */
  draft?: boolean
  first: string
  last?: string
  note?: ReactNode
}

export function TaskRow({ task, courseId, draft, first, last, note }: Props) {
  const change = useChangeTask()
  const [moving, setMoving] = useState(false)
  const name = taskName(task)
  const open = task.status === 'todo'
  const to =
    task.activity === 'read'
      ? `/courses/${courseId}/topics`
      : `/courses/${courseId}/tests${task.topic_id ? `?topic=${task.topic_id}` : ''}`
  return (
    <li className="px-4 py-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        {!draft && (
          <input
            type="checkbox"
            className="size-6 shrink-0 accent-brand"
            aria-label={`Done: ${name}`}
            checked={((change.isPending && change.variables.status) || task.status) === 'done'}
            disabled={change.isPending || task.status === 'skipped'}
            onChange={(e) => change.mutate({ id: task.id, status: e.target.checked ? 'done' : 'todo' })}
          />
        )}
        <span className={cn('min-w-44 flex-1 font-semibold wrap-anywhere', !open && 'text-muted line-through')}>
          {name}
        </span>
        <span className="text-sm text-muted tabular-nums">{task.minutes} min</span>
        {task.status === 'done' && (
          <span className="text-sm font-semibold">{task.proven ? 'Done, shown by your answers' : 'Done'}</span>
        )}
        {task.status === 'skipped' && <span className="text-sm font-semibold">Skipped</span>}
      </div>
      {note}
      <p className="mt-1 max-w-prose text-muted wrap-anywhere">{task.evidence}</p>
      {task.advice && <p className="mt-1 max-w-prose wrap-anywhere">Tip: {task.advice}</p>}
      {task.missed_on && (
        <p className="mt-1 text-sm font-semibold text-danger">Missed on {formatShortDay(`${task.missed_on}T00:00:00`)}</p>
      )}
      <div className="mt-1 -ml-4 flex flex-wrap items-center">
        {open && !draft && (
          <Link to={to} aria-label={`Start: ${name}`} className={buttonClass('quiet')}>
            Start
          </Link>
        )}
        {open && (
          <Button variant="quiet" aria-label={`Move: ${name}`} aria-expanded={moving} onClick={() => setMoving(!moving)}>
            Move
          </Button>
        )}
        {task.status !== 'done' && (
          <Button
            variant="quiet"
            aria-label={`${open ? 'Skip' : 'Bring back'}: ${name}`}
            busy={change.isPending}
            onClick={() => change.mutate({ id: task.id, status: open ? 'skipped' : 'todo' })}
          >
            {open ? 'Skip' : 'Bring back'}
          </Button>
        )}
      </div>
      {moving && open && (
        <form
          className="mt-2 flex flex-wrap items-end gap-3"
          onSubmit={(event) => {
            event.preventDefault()
            const day = String(new FormData(event.currentTarget).get('due_on'))
            change.mutate({ id: task.id, due_on: day }, { onSuccess: () => setMoving(false) })
          }}
        >
          <TextField
            label="New day"
            name="due_on"
            type="date"
            required
            min={first}
            max={last}
            defaultValue={task.due_on}
            error={fieldErrors(change.error).due_on}
          />
          <Button type="submit" variant="secondary" busy={change.isPending}>
            Move task
          </Button>
        </form>
      )}
      {change.error && !fieldErrors(change.error).due_on && (
        <div className="mt-2">
          <FormError error={change.error} />
        </div>
      )}
    </li>
  )
}
