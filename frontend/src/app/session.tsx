import { useQuery, useQueryClient } from '@tanstack/react-query'
import { createContext, type ReactNode, use, useEffect, useState } from 'react'

import { LoadError, Loading } from '../components/ui/states'
import { api, call, refreshSession, setAccessToken, whenSignedOut } from '../lib/api'

type Status = 'loading' | 'signed-in' | 'signed-out'
type Session = { status: Status; signIn: (token: string) => void; signOut: () => Promise<void> }

const SessionContext = createContext<Session | null>(null)

export function SessionProvider({ children }: { children: ReactNode }) {
  const queries = useQueryClient()
  const [status, setStatus] = useState<Status>('loading')
  const [error, setError] = useState<Error | null>(null)

  const restore = () =>
    refreshSession().then(
      (ok) => {
        setError(null)
        setStatus(ok ? 'signed-in' : 'signed-out')
      },
      () => setError(new Error('Could not reach the server. It may still be starting. Trying again…')),
    )

  // A server needs a moment after a restart, so the page opens by itself when it is ready.
  useEffect(() => {
    if (!error) return
    const timer = setTimeout(restore, 3000)
    return () => clearTimeout(timer)
  }, [error])

  useEffect(() => {
    whenSignedOut(() => {
      queries.clear()
      setStatus('signed-out')
    })
    restore()
    // oxlint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const session: Session = {
    status,
    signIn(token) {
      queries.clear()
      setAccessToken(token)
      setStatus('signed-in')
    },
    async signOut() {
      await call(api.POST('/api/v1/auth/logout'))
      setAccessToken(null)
      queries.clear()
      setStatus('signed-out')
    },
  }

  if (error)
    return (
      <main className="mx-auto max-w-lg p-6 pt-24">
        <LoadError error={error} onRetry={restore} />
      </main>
    )
  if (status === 'loading') return <Loading label="Opening ExamReady…" />
  return <SessionContext value={session}>{children}</SessionContext>
}

export function useSession(): Session {
  const session = use(SessionContext)
  if (!session) throw new Error('useSession needs SessionProvider')
  return session
}

export function useMe() {
  return useQuery({ queryKey: ['me'], queryFn: () => call(api.GET('/api/v1/me')) })
}
