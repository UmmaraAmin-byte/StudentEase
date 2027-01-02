import type { CourseMarks, GradedPart } from '../../lib/api'
import { cn } from '../../lib/cn'
import { average, isLab, pieces } from './grades'

type Props = { marks: CourseMarks; onChange: (parts: GradedPart[]) => void }

const field = 'min-h-11 w-13 sm:w-16 rounded-lg border border-field bg-surface px-2 text-right text-base tabular-nums'

const toNumber = (text: string) => (text.trim() === '' || !Number.isFinite(Number(text)) ? null : Number(text))

/** One row for each part, with a pair of fields for each quiz, assignment or exam. */
export function MarksTable({ marks, onChange }: Props) {
  const all = pieces(marks)
  const change = (part: number, place: number, values: Partial<GradedPart['marks'][number]>) =>
    onChange(
      marks.parts.map((p, i) =>
        i === part ? { ...p, marks: p.marks.map((m, j) => (j === place ? { ...m, ...values } : m)) } : p,
      ),
    )
  const halves = [
    ['Theory', marks.parts.flatMap((p, i) => (isLab(p.kind) ? [] : [i]))],
    ['Lab', marks.parts.flatMap((p, i) => (isLab(p.kind) ? [i] : []))],
  ] as const
  return (
    <div className="space-y-6">
      {halves.map(
        ([title, list]) =>
          list.length > 0 && (
            <div key={title} className="rounded-2xl border border-line bg-surface">
              {marks.lab_credits > 0 && (
                <h3 className="border-b border-line px-5 py-3 text-lg font-bold">
                  {title}{' '}
                  <span className="ml-2 font-sans text-base font-normal text-muted">
                    counts {Math.round(title === 'Lab' ? marks.lab_share : 100 - marks.lab_share)}%
                  </span>
                </h3>
              )}
              <ul className="divide-y divide-line">
                {list.map((i) => {
                  const part = marks.parts[i]
                  const mean = average(all.filter((p) => p.part === i))
                  return (
                    <li key={i} className="grid gap-x-6 gap-y-2 px-5 py-4 md:grid-cols-[11rem_1fr_4rem] md:items-center">
                      <div>
                        <p className="font-semibold wrap-anywhere">{part.name}</p>
                        <p className="text-sm text-muted">
                          {part.weight}% of the {title.toLowerCase()}
                        </p>
                      </div>
                      <div className="flex flex-wrap gap-x-3 gap-y-2 sm:gap-x-6">
                        {part.marks.map((m, j) => {
                          const wrong = m.got != null && (m.got < 0 || m.got > m.out_of)
                          const label = part.marks.length > 1 ? `${part.name} ${j + 1}` : part.name
                          return (
                            <span key={j} className="flex items-center gap-1.5">
                              <input
                                type="number"
                                inputMode="decimal"
                                min={0}
                                max={m.out_of}
                                step="any"
                                aria-label={`${label}, marks`}
                                aria-invalid={wrong || undefined}
                                value={m.got ?? ''}
                                onChange={(e) => change(i, j, { got: toNumber(e.target.value) })}
                                className={cn(field, wrong && 'border-2 border-danger')}
                              />
                              <span className="text-muted">of</span>
                              <input
                                type="number"
                                inputMode="decimal"
                                min={1}
                                step="any"
                                aria-label={`${label}, out of`}
                                value={m.out_of || ''}
                                onChange={(e) => change(i, j, { out_of: toNumber(e.target.value) ?? 0 })}
                                className={cn(field, 'border-line text-muted')}
                              />
                            </span>
                          )
                        })}
                      </div>
                      <p className="font-semibold tabular-nums md:text-right">
                        {mean == null ? <span className="font-normal text-muted">Open</span> : `${Math.round(mean)}%`}
                      </p>
                    </li>
                  )
                })}
              </ul>
            </div>
          ),
      )}
    </div>
  )
}
