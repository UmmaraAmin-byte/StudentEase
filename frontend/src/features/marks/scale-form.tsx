import { type FormEvent, useState } from 'react'

import { Button } from '../../components/ui/button'
import { TextField } from '../../components/ui/field'
import { FormError } from '../../components/ui/states'
import type { Grading } from '../../lib/api'
import { isLab } from './grades'
import { PartsEditor } from './parts-editor'
import { useSaveGrading } from './queries'

const cell = 'min-h-11 w-full rounded-lg border border-field bg-surface px-2 text-base'

/** The rules of the student's own university. Everyone starts with those of COMSATS. */
export function ScaleForm({ rules, onSaved }: { rules: Grading; onSaved: () => void }) {
  const [name, setName] = useState(rules.name)
  const [rounds, setRounds] = useState(rules.rounds)
  const [apart, setApart] = useState(rules.passes_apart)
  const [bands, setBands] = useState(() =>
    rules.bands.map((b, key) => ({ key, letter: b.letter, lowest: String(b.lowest), points: String(b.points) })),
  )
  const [theory, setTheory] = useState(rules.parts.filter((p) => !isLab(p.kind)))
  const [lab, setLab] = useState(rules.parts.filter((p) => isLab(p.kind)))
  const save = useSaveGrading(onSaved)
  const change = (key: number, values: object) => setBands(bands.map((b) => (b.key === key ? { ...b, ...values } : b)))

  function submit(event: FormEvent) {
    event.preventDefault()
    save.mutate({
      ...rules,
      name,
      rounds,
      passes_apart: apart,
      bands: bands
        .map((b) => ({ letter: b.letter.trim(), lowest: Number(b.lowest), points: Number(b.points) }))
        .sort((a, b) => b.lowest - a.lowest),
      parts: [...theory, ...lab],
    })
  }

  return (
    <form onSubmit={submit} className="space-y-6">
      <TextField label="University" required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />
      <fieldset>
        <legend className="text-lg font-bold">Grades</legend>
        <div aria-hidden className="mt-2 grid grid-cols-[1fr_1fr_1fr_2.75rem] gap-2 text-sm text-muted">
          <span>Grade</span>
          <span>From, %</span>
          <span>Points</span>
        </div>
        <ul className="mt-1 space-y-2">
          {bands.map((b, i) => (
            <li key={b.key} className="grid grid-cols-[1fr_1fr_1fr_2.75rem] gap-2">
              <input aria-label={`Grade ${i + 1}`} required maxLength={3} value={b.letter} onChange={(e) => change(b.key, { letter: e.target.value })} className={cell} />
              <input aria-label={`${b.letter} starts at, %`} type="number" min={0} max={100} step="any" required value={b.lowest} onChange={(e) => change(b.key, { lowest: e.target.value })} className={cell} />
              <input aria-label={`Grade points of ${b.letter}`} type="number" min={0} max={5} step="any" required value={b.points} onChange={(e) => change(b.key, { points: e.target.value })} className={cell} />
              <Button variant="quiet" className="px-0 text-danger" aria-label={`Remove ${b.letter}`} onClick={() => setBands(bands.filter((o) => o.key !== b.key))}>
                ×
              </Button>
            </li>
          ))}
        </ul>
        {bands.length < 20 && (
          <Button
            variant="quiet"
            className="mt-1 -ml-4"
            onClick={() => setBands([...bands, { key: Math.max(-1, ...bands.map((b) => b.key)) + 1, letter: '', lowest: '', points: '' }])}
          >
            Add a grade
          </Button>
        )}
      </fieldset>
      <div>
        {(
          [
            [rounds, setRounds, 'Round to the nearest whole number, so 79.5 counts as 80'],
            [apart, setApart, 'Theory and lab must both be passed'],
          ] as const
        ).map(([on, set, text]) => (
          <label key={text} className="flex min-h-11 items-center gap-3">
            <input type="checkbox" checked={on} onChange={(e) => set(e.target.checked)} className="size-5 shrink-0 accent-brand" />
            <span>{text}</span>
          </label>
        ))}
      </div>
      <div>
        <p className="mb-3 text-muted">What a new course is graded by. Each course can have its own scheme.</p>
        <PartsEditor lab={false} parts={theory} onChange={setTheory} />
        <div className="mt-6">
          <PartsEditor lab parts={lab} onChange={setLab} />
        </div>
      </div>
      <FormError error={save.error} />
      <Button type="submit" busy={save.isPending} className="w-full">
        Save
      </Button>
    </form>
  )
}
