import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'

import { useSession } from '../../app/session'
import { Button } from '../../components/ui/button'
import { TextField } from '../../components/ui/field'
import { fieldErrors, FormError } from '../../components/ui/states'
import { api, call } from '../../lib/api'
import { formText } from '../../lib/form'
import { useSite } from '../../lib/site'
import { AuthCard } from './auth-pages'

const link = 'font-semibold text-brand underline underline-offset-2'

/** The token from the email. It is taken out of the address, so it does not stay in the history. */
function useToken() {
  const [token] = useState(() => window.location.hash.slice(1))
  useEffect(() => window.history.replaceState(window.history.state, '', window.location.pathname), [])
  return token
}

export function ForgotPage() {
  const site = useSite()
  const ask = useMutation({
    mutationFn: (email: string) => call(api.POST('/api/v1/auth/forgot', { body: { email } })),
  })
  const back = (
    <Link to="/login" className={link}>
      Back to log in
    </Link>
  )
  if (site.data && !site.data.sends_email)
    return (
      <AuthCard title="Forgotten password" footer={back}>
        <p>
          This server cannot send email. Ask the person who runs it for a link to choose a new password
          {site.data.operator_contact && <>: {site.data.operator_contact}</>}.
        </p>
      </AuthCard>
    )
  if (ask.isSuccess)
    return (
      <AuthCard title="Look in your inbox" footer={back}>
        <p role="status">
          If there is an account with the email {ask.variables}, a link to choose a new password is on its
          way. It works for 1 hour. Look in the spam folder too.
        </p>
      </AuthCard>
    )
  return (
    <AuthCard title="Forgotten password" footer={back}>
      <form
        className="space-y-5"
        onSubmit={(event) => {
          event.preventDefault()
          ask.mutate(formText(new FormData(event.currentTarget), 'email'))
        }}
      >
        <FormError error={ask.error} />
        <p>Enter the email of your account. You get a link to choose a new password.</p>
        <TextField label="Email" name="email" type="email" autoComplete="email" required error={fieldErrors(ask.error).email} />
        <Button type="submit" busy={ask.isPending} className="w-full">
          Send the link
        </Button>
      </form>
    </AuthCard>
  )
}

export function ResetPage() {
  const token = useToken()
  const reset = useMutation({
    mutationFn: (password: string) => call(api.POST('/api/v1/auth/reset', { body: { token, password } })),
  })
  if (reset.isSuccess)
    return (
      <AuthCard title="Password changed" footer="You were logged out on every device.">
        <p role="status" className="mb-4">
          Your new password works now.
        </p>
        <Link to="/login" className={link}>
          Log in
        </Link>
      </AuthCard>
    )
  return (
    <AuthCard
      title="Choose a new password"
      footer={
        <Link to="/forgot" className={link}>
          Ask for a new link
        </Link>
      }
    >
      <form
        className="space-y-5"
        onSubmit={(event) => {
          event.preventDefault()
          reset.mutate(String(new FormData(event.currentTarget).get('password')))
        }}
      >
        <FormError error={reset.error} />
        <TextField
          label="New password"
          name="password"
          type="password"
          autoComplete="new-password"
          required
          minLength={10}
          maxLength={128}
          hint="At least 10 characters. A few unrelated words work well."
          error={fieldErrors(reset.error).password}
        />
        <Button type="submit" busy={reset.isPending} className="w-full">
          Change password
        </Button>
      </form>
    </AuthCard>
  )
}

export function ConfirmPage() {
  const token = useToken()
  const { status } = useSession()
  const queries = useQueryClient()
  const confirm = useMutation({
    mutationFn: () => call(api.POST('/api/v1/auth/confirm', { body: { token } })),
    onSuccess: () => queries.invalidateQueries({ queryKey: ['me'] }),
  })
  const sent = useRef(false)
  useEffect(() => {
    // The link works once, and React runs this twice while developing.
    if (!sent.current) confirm.mutate()
    sent.current = true
    // oxlint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  const go = (
    <Link to={status === 'signed-in' ? '/dashboard' : '/login'} className={link}>
      {status === 'signed-in' ? 'Go to your dashboard' : 'Log in'}
    </Link>
  )
  return (
    <AuthCard title="Confirm your email" footer={go}>
      {confirm.error ? (
        <FormError error={confirm.error} />
      ) : (
        <p role="status">{confirm.isSuccess ? 'Your email address is confirmed.' : 'One moment…'}</p>
      )}
    </AuthCard>
  )
}
