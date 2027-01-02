import { type FormEvent, useState } from 'react'

import { Button } from '../../components/ui/button'
import { TextField } from '../../components/ui/field'
import { FormError } from '../../components/ui/states'
import type { CourseMarks, GradedPart } from '../../lib/api'
import { isLab } from './grades'
import { PartsEditor } from './parts-editor'
import { useSaveMarks } from './queries'

type Props = { marks: CourseMarks; theoryParts: GradedPart[]; labParts: GradedPart[]; onSaved: () => void }

const round = (n: number) => Math.round(n * 100) / 100

/** Credit hours, the lab, and what each part of one course counts. */
export function SchemeForm({ marks, theoryParts, labParts, onSaved }: Props) {
  const [credits, setCredits] = useState([marks.theory_credits, marks.lab_credits])
  const [share, setShare] = useState(marks.lab_share)
  const own = (lab: boolean) => marks.parts.filter((p) => isLab(p.kind) === lab)
  const [theory, setTheory] = useState(own(false).length ? own(false) : theoryParts)
  const [lab, setLab] = useState(own(true).length ? own(true) : labParts)
  const save = useSaveMarks(onSaved)
  const hasLab = credits[1] > 0

  function setHours(next: number[]) {
    setCredits(next)
    // The lab counts as much as its credit hours: one of four is 25%.
    const total = next[0] + next[1]
    setShare(total ? round((100 * next[1]) / total) : 0)
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    save.mutate({
      ...marks,
      theory_credits: credits[0],
      lab_credits: credits[1],
      lab_share: hasLab ? share : 0,
      parts: hasLab ? [...theory, ...lab] : theory,
    })
  }

  return (
    <form onSubmit={submit} className="space-y-6">
      <div className="grid grid-cols-2 gap-4">
        <TextField
          label="Theory credit hours"
          type="number"
          min={0}
          max={12}
          required
          defaultValue={credits[0]}
          onChange={(e) => setHours([e.target.valueAsNumber || 0, credits[1]])}
        />
        <TextField
          label="Lab credit hours"
          type="number"
          min={0}
          max={12}
          required
          defaultValue={credits[1]}
          onChange={(e) => setHours([credits[0], e.target.valueAsNumber || 0])}
        />
      </div>
      <p className="text-sm text-muted">
        A course written as 4(3,1) has 3 theory and 1 lab credit hours. One lab credit hour is three hours in
        the lab each week.
      </p>
      {hasLab && (
        <TextField
          label="The lab counts, %"
          type="number"
          min={0}
          max={100}
          step="any"
          required
          value={share}
          onChange={(e) => setShare(e.target.valueAsNumber || 0)}
          hint="Worked out from the credit hours. Change it if your teacher says something else."
        />
      )}
      <PartsEditor lab={false} parts={theory} onChange={setTheory} />
      {hasLab && <PartsEditor lab parts={lab} onChange={setLab} />}
      <FormError error={save.error} />
      <Button type="submit" busy={save.isPending} className="w-full">
        Save
      </Button>
    </form>
  )
}
