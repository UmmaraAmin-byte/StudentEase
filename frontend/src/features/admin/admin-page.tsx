import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, type ReactNode, useState } from 'react'
import { Navigate } from 'react-router'

import { useMe } from '../../app/session'
import { Button } from '../../components/ui/button'
import { Dialog } from '../../components/ui/dialog'
import { TextField } from '../../components/ui/field'
import { FormError, LoadError, Loading } from '../../components/ui/states'
import { api, call } from '../../lib/api'
import type { components } from '../../lib/api-types'
import { formText } from '../../lib/form'
import { daysLeft, longDate, rupees } from '../../lib/access'
import { useSite } from '../../lib/site'

type Overview = components['schemas']['OverviewOut']
type Person = components['schemas']['AccountOut']

const counted = [
  ['signups', 'New accounts'],
  ['ai_requests', 'AI requests'],
  ['ai_failures', 'AI failures'],
  ['files_failed', 'Files failed'],
  ['jobs_failed', 'Jobs failed'],
  ['server_errors', 'Server errors'],
] as const

function Fact({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="rounded-2xl border border-line bg-surface p-4">
      <dt className="text-muted">{name}</dt>
      <dd className="mt-1 text-2xl font-bold">{children}</dd>
    </div>
  )
}

function Facts({ data, sells }: { data: Overview; sells: boolean }) {
  return (
    <>
      <section className="mb-8">
        <h2 className="mb-3 text-2xl font-bold">Needs attention</h2>
        {data.problems.length ? (
          <ul className="space-y-2">
            {data.problems.map((problem) => (
              <li key={problem} className="rounded-lg bg-danger-soft px-4 py-3 text-danger">
                {problem}
              </li>
            ))}
          </ul>
        ) : (
          <p>Everything works.</p>
        )}
      </section>
      <dl className="mb-8 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Fact name="Students">{data.students}</Fact>
        {data.samples > 0 && <Fact name="Sample students">{data.samples}</Fact>}
        <Fact name="New in 7 days">{data.new_this_week}</Fact>
        <Fact name="Active in 24 hours">{data.active_today}</Fact>
        {sells && <Fact name="With a paid pass">{data.paying}</Fact>}
        {sells && <Fact name="Paid online so far">{rupees(data.income_pkr)}</Fact>}
        <Fact name="AI requests today">
          {data.ai_used}
          {data.ai_allowed > 0 && ` of ${data.ai_allowed}`}
        </Fact>
        <Fact name="Jobs waiting">{data.waiting_jobs}</Fact>
        <Fact name="Last backup">{data.last_backup ? longDate(data.last_backup) : 'None'}</Fact>
        <Fact name="Prediction model">{data.model ?? 'Not running'}</Fact>
      </dl>
      <h2 className="mb-3 text-2xl font-bold">Last 14 days</h2>
      <div
        role="region"
        aria-label="Last 14 days"
        tabIndex={0}
        className="mb-8 overflow-x-auto rounded-2xl border border-line bg-surface"
      >
        <table className="w-full min-w-2xl text-right tabular-nums">
          <thead className="text-muted">
            <tr className="border-b border-line">
              <th scope="col" className="px-4 py-3 text-left">
                Day
              </th>
              {counted.map(([key, label]) => (
                <th key={key} scope="col" className="px-4 py-3">
                  {label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.days.map(({ day, counts }) => (
              <tr key={day} className="border-b border-line last:border-0">
                <th scope="row" className="px-4 py-2 text-left font-normal whitespace-nowrap">
                  {longDate(day)}
                </th>
                {counted.map(([key]) => (
                  <td key={key} className="px-4 py-2">
                    {counts[key]}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

function PersonRow({ person, sells }: { person: Person; sells: boolean }) {
  const queries = useQueryClient()
  const [adding, setAdding] = useState(false)
  const change = useMutation({
    mutationFn: (body: { closed?: boolean; add_days?: number }) =>
      call(api.PATCH('/api/v1/admin/accounts/{account_id}', { params: { path: { account_id: person.id } }, body })),
    onSuccess: () => {
      setAdding(false)
      return queries.invalidateQueries({ queryKey: ['admin'] })
    },
  })
  const facts = [
    `Joined ${longDate(person.created_at)}`,
    person.email_confirmed_at ? 'email confirmed' : 'email not confirmed',
    person.access_until &&
      (daysLeft(person.access_until)
        ? `open until ${longDate(person.access_until)}`
        : `ended ${longDate(person.access_until)}`),
    person.sample && 'sample student',
    person.role === 'admin' && 'administrator',
    person.closed_at && 'closed',
  ].filter(Boolean)
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line px-4 py-3 last:border-0">
      <div className="min-w-0 grow basis-72">
        <p className="font-semibold wrap-anywhere">{person.full_name}</p>
        <p className="wrap-anywhere">{person.email}</p>
        <p className="text-sm text-muted">{facts.join(', ')}</p>
        {change.error && !adding && <FormError error={change.error} />}
      </div>
      {sells && person.role !== 'admin' && (
        <Button variant="secondary" aria-label={`Add days for ${person.email}`} onClick={() => setAdding(true)}>
          Add days
        </Button>
      )}
      {person.role !== 'admin' && (
        <Button
          variant="secondary"
          className={person.closed_at ? undefined : 'text-danger'}
          busy={change.isPending}
          aria-label={`${person.closed_at ? 'Open again' : 'Close'}: ${person.email}`}
          onClick={() => change.mutate({ closed: !person.closed_at })}
        >
          {person.closed_at ? 'Open again' : 'Close'}
        </Button>
      )}
      <Dialog
        open={adding}
        onClose={() => setAdding(false)}
        title="Add days"
        description={`For ${person.email}, for example after a bank transfer. A negative number takes days away.`}
      >
        <form
          className="space-y-5"
          onSubmit={(event) => {
            event.preventDefault()
            change.mutate({ add_days: Number(formText(new FormData(event.currentTarget), 'days')) })
          }}
        >
          <FormError error={change.error} />
          <TextField label="Days" name="days" type="number" min={-366} max={366} required defaultValue={30} />
          <Button type="submit" busy={change.isPending}>
            Add
          </Button>
        </form>
      </Dialog>
    </li>
  )
}

const SIZE = 20

function People({ sells }: { sells: boolean }) {
  const [q, setQ] = useState('')
  const [page, setPage] = useState(0)
  const found = useQuery({
    queryKey: ['admin', 'accounts', q, page],
    queryFn: () =>
      call(api.GET('/api/v1/admin/accounts', { params: { query: { q, limit: SIZE, offset: page * SIZE } } })),
    placeholderData: (old) => old,
  })
  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setQ(formText(new FormData(event.currentTarget), 'q'))
    setPage(0)
  }
  return (
    <section>
      <h2 className="mb-3 text-2xl font-bold">Accounts</h2>
      <form onSubmit={search} className="mb-4 flex max-w-xl items-end gap-3">
        <div className="grow">
          <TextField label="Name or email" name="q" type="search" />
        </div>
        <Button type="submit">Search</Button>
      </form>
      {found.error ? (
        <LoadError error={found.error} onRetry={() => found.refetch()} />
      ) : found.data ? (
        <>
          <p role="status" className="mb-3 text-muted">
            {found.data.total} found
          </p>
          <ul className="rounded-2xl border border-line bg-surface empty:hidden">
            {found.data.items.map((person) => (
              <PersonRow key={person.id} person={person} sells={sells} />
            ))}
          </ul>
          {found.data.total > SIZE && (
            <div className="mt-4 flex gap-3">
              <Button variant="secondary" disabled={!page} onClick={() => setPage(page - 1)}>
                Newer
              </Button>
              <Button
                variant="secondary"
                disabled={(page + 1) * SIZE >= found.data.total}
                onClick={() => setPage(page + 1)}
              >
                Older
              </Button>
            </div>
          )}
        </>
      ) : (
        <Loading label="Loading accounts…" />
      )}
    </section>
  )
}

export function AdminPage() {
  const me = useMe()
  const site = useSite()
  const admin = me.data?.role === 'admin'
  const overview = useQuery({
    queryKey: ['admin', 'overview'],
    queryFn: () => call(api.GET('/api/v1/admin/overview')),
    refetchInterval: 60_000,
    enabled: admin,
  })
  if (me.data && !admin) return <Navigate to="/dashboard" replace />
  const sells = (site.data?.price_pkr ?? 0) > 0
  return (
    <>
      <h1 className="mb-8 text-4xl font-extrabold tracking-tight">Running ExamReady</h1>
      {overview.error ? (
        <LoadError error={overview.error} onRetry={() => overview.refetch()} />
      ) : overview.data ? (
        <>
          <Facts data={overview.data} sells={sells} />
          <People sells={sells} />
        </>
      ) : (
        <Loading label="Loading…" />
      )}
    </>
  )
}
