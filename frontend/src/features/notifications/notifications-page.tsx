import { Link } from 'react-router'

import { Button } from '../../components/ui/button'
import { Empty, FormError, LoadError, Loading } from '../../components/ui/states'
import { cn } from '../../lib/cn'
import { useNotices, useRead } from './queries'

export function NotificationsPage() {
  const notices = useNotices()
  const read = useRead()
  if (notices.error) return <LoadError error={notices.error} onRetry={() => notices.refetch()} />
  if (!notices.data) return <Loading label="Loading your notifications…" />
  const unread = notices.data.some((n) => !n.read_at)
  return (
    <>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-4xl font-extrabold tracking-tight">Notifications</h1>
        {unread && (
          <Button variant="secondary" busy={read.isPending} onClick={() => read.mutate(null)}>
            Mark all as read
          </Button>
        )}
      </div>
      <FormError error={read.error} />
      {notices.data.length === 0 ? (
        <Empty title="Nothing yet">
          Plans that need your answer, today’s tasks and coming exams appear here.
        </Empty>
      ) : (
        <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
          {notices.data.map((n) => (
            <li key={n.id}>
              <Link
                to={n.path}
                onClick={() => !n.read_at && read.mutate(n.id)}
                className="flex min-h-14 flex-wrap items-center gap-x-4 px-4 py-2 hover:bg-page"
              >
                <span className={cn('min-w-48 flex-1 wrap-anywhere', !n.read_at && 'font-bold')}>
                  {!n.read_at && <span className="sr-only">New: </span>}
                  {n.body}
                </span>
                <span className="text-sm text-muted">
                  {new Date(n.created_at).toLocaleString(undefined, {
                    day: 'numeric',
                    month: 'short',
                    hour: '2-digit',
                    minute: '2-digit',
                  })}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </>
  )
}
