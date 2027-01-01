import { useMutation } from '@tanstack/react-query'
import type { FormEvent, ReactNode } from 'react'
import { Link } from 'react-router'

import { Logo } from '../../app/layout'
import { useSession } from '../../app/session'
import { Button } from '../../components/ui/button'
import { TextField } from '../../components/ui/field'
import { fieldErrors, FormError } from '../../components/ui/states'
import { api, call } from '../../lib/api'
import { formText } from '../../lib/form'
import { Agree, agreed } from './agree'

export function AuthCard({ title, children, footer }: { title: string; children: ReactNode; footer: ReactNode }) {
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center px-4 py-10">
      <Link to="/" className="mb-8 self-start">
        <Logo />
      </Link>
      <div className="rounded-2xl border border-line bg-surface p-6 sm:p-8">
        <h1 className="mb-6 text-3xl font-bold">{title}</h1>
        {children}
      </div>
      <p className="mt-6 text-center text-muted">{footer}</p>
    </main>
  )
}

const link = 'font-semibold text-brand underline underline-offset-2'

export function LoginPage() {
  const { signIn } = useSession()
  const login = useMutation({
    mutationFn: (body: { email: string; password: string }) =>
      call(api.POST('/api/v1/auth/login', { body })),
    onSuccess: (token) => signIn(token.access_token),
  })
  const errors = fieldErrors(login.error)

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    login.mutate({ email: formText(form, 'email'), password: String(form.get('password')) })
  }

  return (
    <AuthCard
      title="Log in"
      footer={
        <>
          New here?{' '}
          <Link to="/register" className={link}>
            Create an account
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-5">
        <FormError error={login.error} />
        <TextField label="Email" name="email" type="email" autoComplete="email" required error={errors.email} />
        <TextField
          label="Password"
          name="password"
          type="password"
          autoComplete="current-password"
          required
          error={errors.password}
        />
        <Button type="submit" busy={login.isPending} className="w-full">
          Log in
        </Button>
        <p>
          <Link to="/forgot" className={link}>
            Forgotten password?
          </Link>
        </p>
      </form>
    </AuthCard>
  )
}

export function RegisterPage() {
  const { signIn } = useSession()
  const register = useMutation({
    mutationFn: (body: { email: string; password: string; full_name: string; time_zone: string }) =>
      call(api.POST('/api/v1/auth/register', { body: { ...body, ...agreed } })),
    onSuccess: (token) => signIn(token.access_token),
  })
  const errors = fieldErrors(register.error)

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    register.mutate({
      email: formText(form, 'email'),
      password: String(form.get('password')),
      full_name: formText(form, 'full_name'),
      time_zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    })
  }

  return (
    <AuthCard
      title="Create an account"
      footer={
        <>
          Already registered?{' '}
          <Link to="/login" className={link}>
            Log in
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-5">
        <FormError error={register.error} />
        <TextField label="Full name" name="full_name" autoComplete="name" required maxLength={120} error={errors.full_name} />
        <TextField label="Email" name="email" type="email" autoComplete="email" required error={errors.email} />
        <TextField
          label="Password"
          name="password"
          type="password"
          autoComplete="new-password"
          required
          minLength={10}
          maxLength={128}
          hint="At least 10 characters. A few unrelated words work well."
          error={errors.password}
        />
        <Agree />
        <Button type="submit" busy={register.isPending} className="w-full">
          Create account
        </Button>
      </form>
    </AuthCard>
  )
}
