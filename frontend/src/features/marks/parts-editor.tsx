import { Button } from '../../components/ui/button'
import { SelectField, TextField } from '../../components/ui/field'
import type { GradedPart } from '../../lib/api'
import { cn } from '../../lib/cn'
import { paperNames } from '../tests/names'
import { isLab } from './grades'

const other = { theory: 'other', lab: 'lab_other' } as const

const kindNames: Record<GradedPart['kind'], string> = { ...paperNames, other: 'Something else', lab_other: 'Something else' }

type Props = { lab: boolean; parts: GradedPart[]; onChange: (parts: GradedPart[]) => void }

/** The rows of the theory or of the lab: what there is, how many, and what it counts. */
export function PartsEditor({ lab, parts, onChange }: Props) {
  const title = lab ? 'Lab' : 'Theory'
  const total = parts.reduce((n, p) => n + p.weight, 0)
  const change = (at: number, values: Partial<GradedPart>) =>
    onChange(parts.map((p, i) => (i === at ? { ...p, ...values } : p)))
  const resize = (part: GradedPart, count: number) =>
    Array.from({ length: Math.min(20, Math.max(1, count || 1)) }, (_, i) => part.marks[i] ?? { got: null, out_of: part.marks[0].out_of })
  return (
    <fieldset>
      <legend className="text-lg font-bold">{title}</legend>
      <ul className="mt-2 space-y-3">
        {parts.map((p, i) => (
          <li key={i} className="grid grid-cols-2 gap-3 rounded-lg border border-line p-3">
            <TextField label="Name" required maxLength={60} value={p.name} onChange={(e) => change(i, { name: e.target.value })} />
            <SelectField label="Kind" value={p.kind} onChange={(e) => change(i, { kind: e.target.value as GradedPart['kind'] })}>
              {(Object.keys(kindNames) as GradedPart['kind'][])
                .filter((k) => isLab(k) === lab)
                .map((k) => (
                  <option key={k} value={k}>
                    {kindNames[k]}
                  </option>
                ))}
            </SelectField>
            <TextField
              label="Counts, %"
              type="number"
              min={0}
              max={100}
              step="any"
              required
              value={Number.isNaN(p.weight) ? '' : p.weight}
              onChange={(e) => change(i, { weight: e.target.valueAsNumber })}
            />
            <TextField
              label="How many"
              type="number"
              min={1}
              max={20}
              required
              defaultValue={p.marks.length}
              onChange={(e) => change(i, { marks: resize(p, e.target.valueAsNumber) })}
            />
            <Button
              variant="quiet"
              className="col-span-2 justify-self-start text-danger"
              onClick={() => onChange(parts.filter((_, j) => j !== i))}
            >
              Remove<span className="sr-only"> {p.name}</span>
            </Button>
          </li>
        ))}
      </ul>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-3">
        <Button
          variant="quiet"
          className="-ml-4"
          onClick={() =>
            onChange([
              ...parts,
              { kind: other[lab ? 'lab' : 'theory'], name: 'Project', weight: Math.max(0, 100 - (total || 0)), marks: [{ got: null, out_of: 100 }] },
            ])
          }
        >
          Add a part to the {title.toLowerCase()}
        </Button>
        <p className={cn('font-semibold', Math.abs(total - 100) > 0.01 && 'text-danger')}>
          {Number.isNaN(total) ? 'Fill in every percentage' : `${Math.round(total * 100) / 100}% of 100%`}
        </p>
      </div>
    </fieldset>
  )
}
