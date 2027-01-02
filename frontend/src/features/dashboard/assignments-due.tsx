import { Link } from 'react-router'

import { LoadError } from '../../components/ui/states'
import { daysUntil } from '../../lib/dates'
import { due } from '../assignments/names'
import { useOpenAssignments } from '../assignments/queries'

export function AssignmentsDue() {
  const open = useOpenAssignments()
  if (open.error) return <LoadError error={open.error} onRetry={() => open.refetch()} />
  if (!open.data?.length) return null
  return (
    <section aria-labelledby="assignments" className="mt-10">
      <h2 id="assignments" className="text-2xl font-bold">
        Assignments to hand in
      </h2>
      <ul className="mt-3 divide-y divide-line rounded-2xl border border-line bg-surface">
        {open.data.map((a) => {
          const days = a.due_on ? daysUntil(`${a.due_on}T00:00:00`) : null
          return (
            <li key={a.id}>
              <Link
                to={`/courses/${a.course_id}/assignments/${a.id}`}
                className="flex min-h-14 flex-wrap items-center gap-x-4 px-4 py-2 hover:bg-page"
              >
                <span className="flex-1 wrap-anywhere">
                  <span className="font-semibold">{a.title || 'New assignment'}</span>
                  <span className="block text-sm text-muted">{a.course}</span>
                </span>
                {days !== null && (
                  <span className={days < 0 ? 'font-semibold text-danger' : 'font-semibold'}>{due(days)}</span>
                )}
              </Link>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
