import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'

import { Empty, LoadError, Loading } from '../../components/ui/states'
import { api, call, type HistoryEvent } from '../../lib/api'

const kinds: Record<HistoryEvent['kind'], string> = {
  test: 'Test',
  plan: 'Plan',
  task: 'Task',
  document: 'Document',
}

const dayOf = (iso: string) =>
  new Date(iso).toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })

export function HistoryPage() {
  const events = useQuery({
    queryKey: ['history'],
    queryFn: () => call(api.GET('/api/v1/me/history')),
    refetchOnMount: 'always',
  })
  if (events.error) return <LoadError error={events.error} onRetry={() => events.refetch()} />
  if (!events.data) return <Loading label="Loading your history…" />
  const days = new Map<string, HistoryEvent[]>()
  for (const e of events.data) days.set(dayOf(e.at), [...(days.get(dayOf(e.at)) ?? []), e])
  return (
    <>
      <h1 className="text-4xl font-extrabold tracking-tight">History</h1>
      <p className="mt-2 mb-8 max-w-prose text-muted">
        The last 100 tests, plans, finished tasks and documents of all your courses.
      </p>
      {events.data.length === 0 && (
        <Empty title="Nothing yet">What you upload, practise and finish appears here.</Empty>
      )}
      {[...days].map(([day, list]) => (
        <section key={day} className="mt-6">
          <h2 className="text-lg font-bold">{day}</h2>
          <ul className="mt-2 divide-y divide-line rounded-2xl border border-line bg-surface">
            {list.map((e, i) => (
              <li key={i}>
                <Link to={e.path} className="flex min-h-12 flex-wrap items-center gap-x-4 px-4 py-2 hover:bg-page">
                  <span className="w-20 text-sm text-muted">{kinds[e.kind]}</span>
                  <span className="min-w-44 flex-1 font-semibold wrap-anywhere">{e.text}</span>
                  <span className="text-sm text-muted wrap-anywhere">{e.course}</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </>
  )
}
