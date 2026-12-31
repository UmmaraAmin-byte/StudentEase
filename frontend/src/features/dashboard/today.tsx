import { Link } from 'react-router'

import { LoadError } from '../../components/ui/states'
import { TaskRow } from '../plan/task-row'
import { useToday } from '../plan/queries'

/** The open tasks of all courses for today, with the ones that were missed. */
export function Today() {
  const today = useToday()
  if (today.error) return <LoadError error={today.error} onRetry={() => today.refetch()} />
  if (!today.data?.length) return null
  const minutes = today.data.reduce((sum, t) => sum + t.minutes, 0)
  const now = new Date()
  const first = [now.getFullYear(), now.getMonth() + 1, now.getDate()]
    .map((n) => String(n).padStart(2, '0'))
    .join('-')
  return (
    <section aria-labelledby="today" className="mt-10">
      <h2 id="today" className="text-2xl font-bold">
        Today’s tasks
      </h2>
      <p className="text-muted">{minutes} minutes in total</p>
      <ul className="mt-3 divide-y divide-line rounded-2xl border border-line bg-surface">
        {today.data.map((task) => (
          <TaskRow
            key={task.id}
            task={task}
            courseId={task.course_id}
            first={first}
            note={
              <Link to={`/courses/${task.course_id}/plan`} className="text-sm font-semibold text-brand underline">
                {task.course}
              </Link>
            }
          />
        ))}
      </ul>
    </section>
  )
}
