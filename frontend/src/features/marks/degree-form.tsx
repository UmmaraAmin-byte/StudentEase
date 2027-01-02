import { type FormEvent, useState } from 'react'

import { Button } from '../../components/ui/button'
import { TextField } from '../../components/ui/field'
import { FormError } from '../../components/ui/states'
import type { Grading } from '../../lib/api'
import { useSaveGrading } from './queries'

type Row = { key: number; name: string; credits: string; gpa: string }

/** Semesters from before the app, and the CGPA that the student wants. */
export function DegreeForm({ rules, onSaved }: { rules: Grading; onSaved: () => void }) {
  const [rows, setRows] = useState<Row[]>(() =>
    rules.earlier.map((s, key) => ({ key, name: s.name, credits: String(s.credits), gpa: String(s.gpa) })),
  )
  const [degree, setDegree] = useState(String(rules.degree_credits ?? ''))
  const [target, setTarget] = useState(String(rules.target_cgpa ?? ''))
  const save = useSaveGrading(onSaved)
  const change = (key: number, values: Partial<Row>) =>
    setRows(rows.map((r) => (r.key === key ? { ...r, ...values } : r)))
  const most = rules.bands[0].points

  function submit(event: FormEvent) {
    event.preventDefault()
    save.mutate({
      ...rules,
      earlier: rows.map((r) => ({ name: r.name, credits: Number(r.credits), gpa: Number(r.gpa) })),
      degree_credits: degree ? Number(degree) : null,
      target_cgpa: target ? Number(target) : null,
    })
  }

  return (
    <form onSubmit={submit} className="space-y-5">
      <div className="grid grid-cols-2 gap-4">
        <TextField label="CGPA I want" type="number" min={0} max={most} step="0.01" value={target} onChange={(e) => setTarget(e.target.value)} />
        <TextField
          label="Credit hours of the degree"
          type="number"
          min={1}
          max={400}
          value={degree}
          onChange={(e) => setDegree(e.target.value)}
        />
      </div>
      <fieldset>
        <legend className="text-lg font-bold">Semesters before this app</legend>
        <p className="text-sm text-muted">From your transcript. Leave out semesters whose courses are in the app.</p>
        <ul className="mt-2 space-y-3">
          {rows.map((r) => (
            <li key={r.key} className="grid grid-cols-2 gap-3 rounded-lg border border-line p-3 sm:grid-cols-[1fr_6rem_6rem]">
              <div className="col-span-2 sm:col-span-1">
                <TextField label="Name" required maxLength={80} value={r.name} onChange={(e) => change(r.key, { name: e.target.value })} />
              </div>
              <TextField label="Credits" type="number" min={1} max={60} required value={r.credits} onChange={(e) => change(r.key, { credits: e.target.value })} />
              <TextField label="GPA" type="number" min={0} max={most} step="0.01" required value={r.gpa} onChange={(e) => change(r.key, { gpa: e.target.value })} />
              <Button variant="quiet" className="col-span-full -ml-2 justify-self-start text-danger" onClick={() => setRows(rows.filter((o) => o.key !== r.key))}>
                Remove<span className="sr-only"> {r.name}</span>
              </Button>
            </li>
          ))}
        </ul>
        {rows.length < 20 && (
          <Button
            variant="quiet"
            className="mt-2 -ml-4"
            onClick={() =>
              setRows([
                ...rows,
                { key: Math.max(-1, ...rows.map((r) => r.key)) + 1, name: `Semester ${rows.length + 1}`, credits: '', gpa: '' },
              ])
            }
          >
            Add a semester
          </Button>
        )}
      </fieldset>
      <FormError error={save.error} />
      <Button type="submit" busy={save.isPending} className="w-full">
        Save
      </Button>
    </form>
  )
}
