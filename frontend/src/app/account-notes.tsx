import { useMutation, useQueryClient } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { Link } from 'react-router'

import { Button } from '../components/ui/button'
import { FormError } from '../components/ui/states'
import { Agree, agreed } from '../features/auth/agree'
import { api, call, type User } from '../lib/api'
import { daysLeft } from '../lib/access'

/** Shown instead of the app until the current terms are accepted. */
export function NewTerms() {
  const queries = useQueryClient()
  const accept = useMutation({
    mutationFn: () => call(api.POST('/api/v1/me/terms', { body: agreed })),
    onSuccess: (me) => queries.setQueryData(['me'], me),
  })
  return (
    <form
      className="mx-auto max-w-xl space-y-5 rounded-2xl border border-line bg-surface p-6 sm:p-8"
      onSubmit={(event) => {
        event.preventDefault()
        accept.mutate()
      }}
    >
      <h1 className="text-3xl font-bold">Our terms have changed</h1>
      <p>
        Please read and accept them to go on. If you do not want to, you can still download your data or
        delete your account in your{' '}
        <Link to="/profile" className="font-semibold text-brand underline">
          profile
        </Link>
        .
      </p>
      <FormError error={accept.error} />
      <Agree />
      <Button type="submit" busy={accept.isPending}>
        Accept and go on
      </Button>
    </form>
  )
}

function Note({ children }: { children: ReactNode }) {
  return (
    <div className="border-b border-line bg-mark/25 print:hidden">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-4 px-4 py-2 sm:px-6">{children}</div>
    </div>
  )
}

/** One line under the header when the student has to do something about their account. */
export function AccountNotes({ me }: { me: User }) {
  const send = useMutation({ mutationFn: () => call(api.POST('/api/v1/auth/confirm/send')) })
  const left = me.access_until ? daysLeft(me.access_until) : null
  const pass = (
    <Link to="/pass" className="py-2 font-semibold underline underline-offset-2">
      See the pass
    </Link>
  )
  if (me.sample)
    return (
      <Note>
        <p>You are looking at an invented student. Names, marks and answers are made up.</p>
        <Link to="/samples" className="py-2 font-semibold underline underline-offset-2">
          All sample students
        </Link>
      </Note>
    )
  if (me.must_confirm_email)
    return (
      <Note>
        <p role="status">
          {send.error
            ? send.error.message
            : send.isSuccess
              ? `Sent. Look in the inbox of ${me.email}, and in the spam folder.`
              : 'Confirm your email address to upload documents and use AI. We sent you a link.'}
        </p>
        {!send.isSuccess && (
          <Button variant="quiet" className="text-ink underline" busy={send.isPending} onClick={() => send.mutate()}>
            Send it again
          </Button>
        )}
      </Note>
    )
  if (left === 0)
    return (
      <Note>
        <p>Your access has ended. Everything you have is still here.</p>
        {pass}
      </Note>
    )
  if (left !== null && left <= 7)
    return (
      <Note>
        <p>
          {left} {left === 1 ? 'day' : 'days'} of access left.
        </p>
        {pass}
      </Note>
    )
  return null
}
