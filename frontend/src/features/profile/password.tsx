import { useMutation } from '@tanstack/react-query'
import { useRef } from 'react'

import { Button } from '../../components/ui/button'
import { TextField } from '../../components/ui/field'
import { fieldErrors, FormError } from '../../components/ui/states'
import { api, call, setAccessToken } from '../../lib/api'

export function Password() {
  const form = useRef<HTMLFormElement>(null)
  const change = useMutation({
    mutationFn: (body: { current: string; new: string }) => call(api.POST('/api/v1/auth/password', { body })),
    onSuccess: (token) => {
      setAccessToken(token.access_token)
      form.current?.reset()
    },
  })
  const errors = fieldErrors(change.error)
  return (
    <section className="mt-8 max-w-xl rounded-2xl border border-line bg-surface p-6">
      <h2 className="mb-4 text-2xl font-bold">Change your password</h2>
      <form
        ref={form}
        className="space-y-5"
        onSubmit={(event) => {
          event.preventDefault()
          const given = new FormData(event.currentTarget)
          change.mutate({ current: String(given.get('current')), new: String(given.get('new')) })
        }}
      >
        <FormError error={change.error} />
        <TextField label="Current password" name="current" type="password" autoComplete="current-password" required error={errors.current} />
        <TextField
          label="New password"
          name="new"
          type="password"
          autoComplete="new-password"
          required
          minLength={10}
          maxLength={128}
          hint="At least 10 characters. You are logged out on other devices."
          error={errors.new}
        />
        <div className="flex flex-wrap items-center gap-4">
          <Button type="submit" variant="secondary" busy={change.isPending}>
            Change password
          </Button>
          <p role="status" className="text-muted">
            {change.isSuccess && 'Password changed'}
          </p>
        </div>
      </form>
    </section>
  )
}
