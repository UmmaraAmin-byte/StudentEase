import { type FormEvent, type ReactNode, useState } from 'react'
import { Navigate, useNavigate } from 'react-router'

import { useMe } from '../../app/session'
import { Button } from '../../components/ui/button'
import { SelectField, TextField } from '../../components/ui/field'
import { FormError, LoadError, Loading } from '../../components/ui/states'
import { ApiError } from '../../lib/api'
import type { components } from '../../lib/api-types'
import { formText } from '../../lib/form'
import { type Filter, SIZE, type Sort, useOpenStudent, useSamples } from './queries'

type Student = components['schemas']['SampleOut']
type Summary = components['schemas']['SampleSummary']

const number = (n: number) => n.toLocaleString('en-GB')
const gpa = (n: number | null) => (n == null ? '–' : n.toFixed(2))
const ready = (n: number | null) => (n == null ? '–' : `${Math.round(n)}%`)

function Fact({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="rounded-2xl border border-line bg-surface p-4">
      <dt className="text-muted">{name}</dt>
      <dd className="mt-1 text-2xl font-bold tabular-nums">{children}</dd>
    </div>
  )
}

function Overview({ summary }: { summary: Summary }) {
  const most = Math.max(...summary.semesters.map((s) => s.students), 1)
  return (
    <>
      <dl className="mt-6 grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Fact name="Students">{number(summary.students)}</Fact>
        <Fact name="Courses">{number(summary.courses)}</Fact>
        <Fact name="Answers in tests">{number(summary.answers)}</Fact>
        <Fact name="Average CGPA">{gpa(summary.cgpa)}</Fact>
        <Fact name="Average readiness">{ready(summary.readiness)}</Fact>
      </dl>
      <section aria-labelledby="sizes" className="mt-6 rounded-2xl border border-line bg-surface p-5">
        <h2 id="sizes" className="text-xl font-bold">
          Students in each semester
        </h2>
        <ul className="mt-3 space-y-2">
          {summary.semesters.map((s) => (
            <li key={s.semester} className="grid grid-cols-[6.5rem_1fr_2.5rem] items-center gap-3 tabular-nums">
              <span>Semester {s.semester}</span>
              <span aria-hidden className="h-3 rounded-full bg-brand" style={{ width: `${(100 * s.students) / most}%` }} />
              <span className="text-right font-semibold">{s.students}</span>
            </li>
          ))}
        </ul>
      </section>
    </>
  )
}

function Row({ student, busy, onOpen }: { student: Student; busy: boolean; onOpen: () => void }) {
  return (
    <li className="flex flex-wrap items-center gap-x-6 gap-y-2 border-b border-line px-4 py-3 last:border-0">
      <div className="min-w-0 grow basis-72">
        <p className="font-semibold wrap-anywhere">{student.full_name}</p>
        <p className="text-sm text-muted wrap-anywhere">
          {student.registration}, {student.programme}, semester {student.semester}
        </p>
        <p className="text-sm text-muted wrap-anywhere">{student.email}</p>
      </div>
      <dl className="flex gap-5 text-sm tabular-nums">
        {(
          [
            ['Courses', student.courses],
            ['CGPA', gpa(student.cgpa)],
            ['Ready', ready(student.readiness)],
          ] as const
        ).map(([name, value]) => (
          <div key={name}>
            <dt className="text-muted">{name}</dt>
            <dd className="text-base font-semibold">{value}</dd>
          </div>
        ))}
      </dl>
      <Button variant="secondary" busy={busy} aria-label={`Open ${student.full_name}`} onClick={onOpen}>
        Open
      </Button>
    </li>
  )
}

export function SamplesPage() {
  const me = useMe()
  const go = useNavigate()
  const [filter, setFilter] = useState<Filter>({ q: '', semester: '', programme: '', sort: 'number', page: 0 })
  const found = useSamples(filter)
  const open = useOpenStudent(() => go('/dashboard'))
  const change = (part: Partial<Filter>) => setFilter((old) => ({ ...old, page: 0, ...part }))
  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    change({ q: formText(new FormData(event.currentTarget), 'q') })
  }

  if (found.error instanceof ApiError && found.error.status === 404) return <Navigate to="/dashboard" replace />
  if (found.error) return <LoadError error={found.error} onRetry={() => found.refetch()} />
  if (!found.data) return <Loading label="Loading the students…" />
  const { items, total, summary, main } = found.data
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-4xl font-extrabold tracking-tight">Sample students</h1>
        {main && me.data?.sample && (
          <Button variant="secondary" busy={open.isPending && open.variables === main.id} onClick={() => open.mutate(main.id)}>
            Back to {main.full_name}
          </Button>
        )}
      </div>
      <p className="mt-3 max-w-prose">
        These students are <strong>invented</strong>, with their names, marks and answers, to show the app with many
        users. Open one to see the app as that student. Accounts of real students never appear here.
      </p>
      <Overview summary={summary} />

      <section aria-labelledby="all" className="mt-10">
        <h2 id="all" className="mb-3 text-2xl font-bold">
          All students
        </h2>
        <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <form onSubmit={search} className="flex items-end gap-2">
            <div className="min-w-0 grow">
              <TextField label="Name or number" name="q" type="search" />
            </div>
            <Button type="submit">Search</Button>
          </form>
          <SelectField label="Semester" value={filter.semester} onChange={(e) => change({ semester: e.target.value })}>
            <option value="">All</option>
            {summary.semesters.map(({ semester }) => (
              <option key={semester} value={semester}>
                Semester {semester}
              </option>
            ))}
          </SelectField>
          <SelectField label="Programme" value={filter.programme} onChange={(e) => change({ programme: e.target.value })}>
            <option value="">All</option>
            {summary.programmes.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </SelectField>
          <SelectField label="Order" value={filter.sort} onChange={(e) => change({ sort: e.target.value as Sort })}>
            <option value="number">By number</option>
            <option value="best_cgpa">Best CGPA first</option>
            <option value="least_ready">Least ready first</option>
          </SelectField>
        </div>
        <p role="status" className="text-muted">
          {number(total)} found
        </p>
        <p className="mb-3 max-w-prose text-muted">
          The CGPA here counts finished semesters. The Grades page of a student adds the grades they are heading for. A dash
          means no finished semester, or too few answers for a score.
        </p>
        <FormError error={open.error} />
        <ul className="rounded-2xl border border-line bg-surface empty:hidden">
          {items.map((s) => (
            <Row key={s.id} student={s} busy={open.isPending && open.variables === s.id} onOpen={() => open.mutate(s.id)} />
          ))}
        </ul>
        {total > SIZE && (
          <div className="mt-4 flex items-center gap-3">
            <Button variant="secondary" disabled={!filter.page} onClick={() => setFilter({ ...filter, page: filter.page - 1 })}>
              Previous
            </Button>
            <Button
              variant="secondary"
              disabled={(filter.page + 1) * SIZE >= total}
              onClick={() => setFilter({ ...filter, page: filter.page + 1 })}
            >
              Next
            </Button>
            <span className="text-muted">
              Page {filter.page + 1} of {Math.ceil(total / SIZE)}
            </span>
          </div>
        )}
      </section>
    </>
  )
}
