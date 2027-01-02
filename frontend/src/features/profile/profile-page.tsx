import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { FormEvent } from 'react'
import { Link } from 'react-router'

import { useMe } from '../../app/session'
import { Button, buttonClass } from '../../components/ui/button'
import { SelectField, TextField } from '../../components/ui/field'
import { fieldErrors, FormError, LoadError, Loading } from '../../components/ui/states'
import { api, call, type Consents, type User } from '../../lib/api'
import { daysLeft, longDate } from '../../lib/access'
import { Account } from './account'
import { Password } from './password'
import { formOptional, formText } from '../../lib/form'

const zones = Intl.supportedValuesOf('timeZone')

function ProfileForm({ user }: { user: User }) {
  const queries = useQueryClient()
  const save = useMutation({
    mutationFn: (form: FormData) =>
      call(
        api.PATCH('/api/v1/me', {
          body: {
            full_name: formText(form, 'full_name'),
            institution: formOptional(form, 'institution'),
            programme: formOptional(form, 'programme'),
            daily_minutes: Number(formText(form, 'daily_minutes')),
            time_zone: formText(form, 'time_zone'),
          },
        }),
      ),
    onSuccess: (saved) => queries.setQueryData(['me'], saved),
  })
  const errors = fieldErrors(save.error)

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    save.mutate(new FormData(event.currentTarget))
  }

  return (
    <form
      onSubmit={submit}
      onChange={() => save.isSuccess && save.reset()}
      className="max-w-xl space-y-5 rounded-2xl border border-line bg-surface p-6"
    >
      <FormError error={save.error} />
      <p className="text-muted">
        Logged in as <span className="font-semibold text-ink wrap-anywhere">{user.email}</span>
      </p>
      <TextField label="Full name" name="full_name" autoComplete="name" required maxLength={120} defaultValue={user.full_name} error={errors.full_name} />
      <TextField label="University or college (optional)" name="institution" maxLength={160} defaultValue={user.institution ?? ''} error={errors.institution} />
      <TextField label="Programme (optional)" name="programme" maxLength={160} defaultValue={user.programme ?? ''} error={errors.programme} />
      <TextField
        label="Study time per day, in minutes"
        name="daily_minutes"
        type="number"
        min={15}
        max={960}
        required
        hint="Between 15 and 960. Study plans will stay within this limit."
        defaultValue={user.daily_minutes}
        error={errors.daily_minutes}
      />
      <SelectField label="Time zone" name="time_zone" defaultValue={user.time_zone} error={errors.time_zone}>
        {!zones.includes(user.time_zone) && <option>{user.time_zone}</option>}
        {zones.map((zone) => (
          <option key={zone}>{zone}</option>
        ))}
      </SelectField>
      <div className="flex items-center gap-4">
        <Button type="submit" busy={save.isPending}>
          Save profile
        </Button>
        <p role="status" className="text-muted">
          {save.isSuccess && 'Profile saved'}
        </p>
      </div>
    </form>
  )
}

const choices = [
  {
    key: 'course_llm',
    label: 'Send passages of my documents, my questions, answers, goals and test results to Google Gemini',
    hint: 'Needed for the topic map, the assistant, practice questions, marking written answers and the agents that make your study plan. Your name and email are never sent.',
  },
  {
    key: 'handwriting_llm',
    label: 'Send my handwritten pages to Google Gemini to read them',
    hint: 'Only pages that look handwritten are sent. Without this, basic text recognition is used, which often misreads handwriting.',
  },
  {
    key: 'model_training',
    label: 'Use my results to improve the predictions',
    hint: 'Nothing of this goes to Google. Only whether an answer was right, its time, format and level are copied, without your name, the question or your words. Turn it off to delete the copies. The page Model shows what it learned.',
  },
] as const

function AiConsents() {
  const queries = useQueryClient()
  const consents = useQuery({
    queryKey: ['consents'],
    queryFn: () => call(api.GET('/api/v1/me/consents')),
  })
  const save = useMutation({
    mutationFn: (body: Omit<Consents, 'ai_available' | 'free_key'>) => call(api.PUT('/api/v1/me/consents', { body })),
    onSuccess: (saved) => queries.setQueryData(['consents'], saved),
  })

  return (
    <section id="ai" className="mt-8 max-w-xl rounded-2xl border border-line bg-surface p-6">
      <h2 className="text-2xl font-bold">AI features</h2>
      {consents.error ? (
        <LoadError error={consents.error} onRetry={() => consents.refetch()} />
      ) : consents.data ? (
        <>
          <p className="mt-2">
            {consents.data.free_key
              ? 'Google may use what is sent to improve its products, and people at Google may read it. Do not allow this for personal or confidential files.'
              : 'Google does not use what is sent to improve its products. It can keep it for a limited time to detect abuse.'}{' '}
            You can turn each one off at any time.
          </p>
          <FormError error={save.error} />
          {choices.map(({ key, label, hint }) => (
            <div key={key} className="mt-4">
              <label className="flex min-h-11 items-start gap-3">
                <input
                  type="checkbox"
                  className="mt-1 size-5 shrink-0 accent-brand"
                  checked={consents.data[key]}
                  disabled={save.isPending}
                  aria-describedby={`${key}-hint`}
                  onChange={(event) => {
                    const { ai_available: _, free_key: __, ...given } = consents.data
                    save.mutate({ ...given, [key]: event.target.checked })
                  }}
                />
                <span className="font-semibold">{label}</span>
              </label>
              <p id={`${key}-hint`} className="text-muted">
                {hint}
              </p>
            </div>
          ))}
          {!consents.data.ai_available && (
            <p className="mt-4 font-medium">
              The AI service is not set up on this server yet, so nothing is sent.
            </p>
          )}
        </>
      ) : (
        <Loading label="Loading your choices…" />
      )}
    </section>
  )
}

function Pass({ until }: { until: string }) {
  return (
    <section className="mt-8 max-w-xl rounded-2xl border border-line bg-surface p-6">
      <h2 className="text-2xl font-bold">Your pass</h2>
      <p className="mt-2 mb-4">
        {daysLeft(until) > 0 ? `Open until ${longDate(until)}.` : `Your access ended on ${longDate(until)}.`}
      </p>
      <Link to="/pass" className={buttonClass('secondary')}>
        See the pass
      </Link>
    </section>
  )
}

export function ProfilePage() {
  const me = useMe()
  return (
    <>
      <h1 className="mb-8 text-4xl font-extrabold tracking-tight">Profile</h1>
      {me.error ? (
        <LoadError error={me.error} onRetry={() => me.refetch()} />
      ) : me.data ? (
        <>
          <ProfileForm user={me.data} />
          {me.data.access_until && <Pass until={me.data.access_until} />}
          <AiConsents />
          <Password />
          <Account />
        </>
      ) : (
        <Loading label="Loading your profile…" />
      )}
    </>
  )
}
