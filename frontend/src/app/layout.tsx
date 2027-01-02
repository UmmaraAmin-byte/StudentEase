import { useMutation } from '@tanstack/react-query'
import { Bell } from 'lucide-react'
import { Link, Navigate, NavLink, Outlet, useLocation } from 'react-router'

import { Button } from '../components/ui/button'
import { cn } from '../lib/cn'
import { useNotices } from '../features/notifications/queries'
import { LegalLinks } from '../features/legal/legal-pages'
import { AccountNotes, NewTerms } from './account-notes'
import { useMe, useSession } from './session'

export function Logo() {
  return (
    <span className="font-display text-xl font-extrabold tracking-tight">
      Exam<span className="marked">Ready</span>
    </span>
  )
}

/** Pages for visitors. A logged-in student goes to the page they asked for. */
export function PublicOnly() {
  const { status } = useSession()
  const from = (useLocation().state as { from?: string } | null)?.from
  return status === 'signed-in' ? <Navigate to={from ?? '/dashboard'} replace /> : <Outlet />
}

const links = [
  ['/dashboard', 'Dashboard'],
  ['/semesters', 'Semesters'],
  ['/grades', 'Grades'],
  ['/history', 'History'],
  ['/model', 'Model'],
  ['/profile', 'Profile'],
] as const

function BellLink() {
  const unread = useNotices().data?.filter((n) => !n.read_at).length ?? 0
  return (
    <Link
      to="/notifications"
      aria-label={unread ? `Notifications, ${unread} new` : 'Notifications'}
      className="relative grid size-11 place-items-center rounded-lg hover:bg-page"
    >
      <Bell aria-hidden className="size-5" />
      {unread > 0 && (
        <span
          aria-hidden
          className="absolute top-0.5 right-0 min-w-5 rounded-full bg-brand px-1 text-center text-xs leading-5 font-bold text-white"
        >
          {unread}
        </span>
      )}
    </Link>
  )
}

export function StudentLayout() {
  const { status, signOut } = useSession()
  const location = useLocation()
  const me = useMe()
  const mustAccept = me.data && !me.data.terms_accepted && location.pathname !== '/profile'
  const shown = [
    ...links,
    ...(me.data?.sees_samples ? [['/samples', 'Students'] as const] : []),
    ...(me.data?.role === 'admin' ? [['/admin', 'Admin'] as const] : []),
  ]
  const leave = useMutation({ mutationFn: signOut })
  if (status !== 'signed-in')
    return <Navigate to="/login" replace state={{ from: location.pathname }} />

  return (
    <div className="min-h-dvh">
      <a
        href="#content"
        className="sr-only focus:not-sr-only focus:absolute focus:z-10 focus:bg-surface focus:p-3"
      >
        Skip to content
      </a>
      <header className="border-b print:hidden border-line bg-surface">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-8 px-4 sm:px-6">
          <Link to="/dashboard" className="py-4">
            <Logo />
          </Link>
          <nav aria-label="Main" className="order-last flex w-full flex-wrap justify-between gap-x-1 text-sm max-[399px]:text-xs sm:text-base sm:justify-start sm:gap-6 sm:order-none sm:w-auto">
            {shown.map(([to, label]) => (
              <NavLink
                key={to}
                to={to}
                className={({ isActive }) =>
                  cn(
                    'border-b-3 border-transparent py-3 font-semibold text-muted hover:text-ink sm:py-5',
                    isActive && 'border-brand text-ink',
                  )
                }
              >
                {label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <BellLink />
            <span className="hidden text-muted md:inline">{me.data?.full_name}</span>
            <Button variant="quiet" busy={leave.isPending} onClick={() => leave.mutate()}>
              {leave.isError ? 'Try logging out again' : 'Log out'}
            </Button>
          </div>
        </div>
      </header>
      {me.data && <AccountNotes me={me.data} />}
      <main id="content" className="mx-auto max-w-6xl px-4 py-8 sm:px-6 sm:py-10">
        {mustAccept ? <NewTerms /> : <Outlet />}
      </main>
      <footer className="mx-auto max-w-6xl px-4 pb-6 print:hidden sm:px-6">
        <LegalLinks />
      </footer>
    </div>
  )
}
