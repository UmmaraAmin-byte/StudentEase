import { Link } from 'react-router'

import { formatShortDay } from '../../lib/dates'
import { usePlan } from '../plan/queries'
import { taskName } from '../plan/tasks'
import { modeNames, percent } from '../tests/names'
import { useTests } from '../tests/queries'

const list = 'mt-3 divide-y divide-line rounded-2xl border border-line bg-surface'
const row = 'flex min-h-12 flex-wrap items-center gap-x-4 px-4 py-2'

export function NextTasks({ courseId }: { courseId: string }) {
  const plan = usePlan(courseId).data?.active
  const next = plan?.tasks.filter((t) => t.status === 'todo').slice(0, 5)
  if (!next?.length) return null
  return (
    <section className="mt-10">
      <h2 className="text-2xl font-bold">Next in your plan</h2>
      <ul className={list}>
        {next.map((t) => (
          <li key={t.id} className={row}>
            <span className="min-w-40 flex-1 font-semibold wrap-anywhere">{taskName(t)}</span>
            <span className="text-sm text-muted">
              {formatShortDay(`${t.due_on}T00:00:00`)}, {t.minutes} min
            </span>
          </li>
        ))}
      </ul>
      <Link to={`/courses/${courseId}/plan`} className="mt-3 inline-block font-semibold text-brand underline">
        See the whole plan
      </Link>
    </section>
  )
}

export function PastTests({ courseId }: { courseId: string }) {
  const done = useTests(courseId).data?.filter((t) => t.stage === 'finished' && t.max_marks)
  if (!done?.length) return null
  return (
    <section className="mt-10">
      <h2 className="text-2xl font-bold">Finished tests</h2>
      <ul className={list}>
        {done.map((t) => (
          <li key={t.id}>
            <Link to={`/courses/${courseId}/tests/${t.id}`} className={`${row} hover:bg-page`}>
              <span className="flex-1 font-semibold">{modeNames[t.mode]}</span>
              <span className="text-sm text-muted">{formatShortDay(t.created_at)}</span>
              <span className="w-12 text-right font-semibold tabular-nums">
                {percent(t.marks ?? 0, t.max_marks!)}%
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  )
}
