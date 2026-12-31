import type { ReactNode } from 'react'

import { ApiError } from '../../lib/api'
import { Button } from './button'

export function Loading({ label }: { label: string }) {
  return (
    <p role="status" className="py-12 text-center text-muted">
      {label}
    </p>
  )
}

export function LoadError({ error, onRetry }: { error: Error; onRetry: () => void }) {
  return (
    <div role="alert" className="rounded-2xl border border-line bg-surface p-8 text-center">
      <p className="mb-4">{error.message}</p>
      <Button variant="secondary" onClick={onRetry}>
        Try again
      </Button>
    </div>
  )
}

export function Empty({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="rounded-2xl border border-dashed border-field px-6 py-12 text-center">
      <h2 className="text-xl font-bold">{title}</h2>
      <div className="mx-auto mt-2 max-w-md text-muted">{children}</div>
    </div>
  )
}

/** Shown above a form. Errors about one field appear beside that field instead. */
export function FormError({ error }: { error: Error | null }) {
  if (!error) return null
  const named = error instanceof ApiError && Object.keys(error.fields).length > 0
  return (
    <p role="alert" className="mb-5 rounded-lg bg-danger-soft px-4 py-3 text-danger">
      {named ? 'Check the marked fields and try again.' : error.message}
    </p>
  )
}

export const fieldErrors = (error: Error | null): Record<string, string> =>
  error instanceof ApiError ? error.fields : {}
