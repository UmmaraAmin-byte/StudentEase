import { useState } from 'react'
import { Link } from 'react-router'

import { Button, buttonClass } from '../../components/ui/button'
import { SelectField } from '../../components/ui/field'
import { FormError } from '../../components/ui/states'
import type { Course, CourseMarks, Grading } from '../../lib/api'
import { useSaveCourse } from '../courses/queries'
import { paperNames, plural } from '../tests/names'
import { atLeast, type Guess, needed, type Need as Needed, paperOf, type Piece } from './grades'

type Props = {
  course: Course
  marks: CourseMarks
  all: Piece[]
  guess: Guess
  rules: Grading
  readiness: number | null
  onTarget: (letter: string) => void
  error: Error | null
}

const EVERYTHING = -1

/** What the student must still get for each grade. */
export function Need({ course, marks, all, guess, rules, readiness, onTarget, error }: Props) {
  const open = [...new Set(all.filter((p) => p.percent == null).map((p) => p.part))]
  const worth = (part: number) =>
    all.filter((p) => p.part === part && p.percent == null).reduce((n, p) => n + p.points, 0)
  const biggest = open.reduce((a, b) => (worth(b) > worth(a) ? b : a))
  const [asked, setAsked] = useState<number | null>(null)
  const part = asked === EVERYTHING || (asked != null && open.includes(asked)) ? asked : biggest
  const chosen = (p: Piece) => part === EVERYTHING || p.part === part
  const grades = rules.bands.filter((b) => b.points > 0)
  const target = grades.find((b) => b.letter === marks.target) ?? grades[Math.min(3, grades.length - 1)]
  const needs = grades.map((band) => ({ band, need: needed(all, chosen, guess, band, rules) }))
  const mine = needs.find((n) => n.band === target)!.need
  const row = marks.parts[part]
  const name =
    part === EVERYTHING
      ? 'everything that is left'
      : `${row.marks.length > 1 ? 'your open' : 'the'} ${row.name.toLowerCase()}`
  const outOf = part !== EVERYTHING && row.marks.length === 1 ? row.marks[0].out_of : null
  const paper = part === EVERYTHING ? null : paperOf(row.kind)
  const isFinal = row?.kind === 'final'
  const goal = Math.min(100, Math.max(1, atLeast(mine.percent)))

  const plan = useSaveCourse(course.id, () => {})
  const makeGoal = () =>
    plan.mutate({
      semester_id: course.semester_id,
      title: course.title,
      code: course.code,
      exam_at: course.exam_at,
      exam_format: course.exam_format,
      target_grade: goal,
    })

  return (
    <section aria-labelledby="need" className="rounded-2xl border border-line bg-surface p-5 sm:p-6">
      <h2 id="need" className="text-2xl font-bold">
        What you need
      </h2>
      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        <SelectField label="I want" value={target.letter} onChange={(e) => onTarget(e.target.value)}>
          {grades.map((b) => (
            <option key={b.letter}>{b.letter}</option>
          ))}
        </SelectField>
        <SelectField label="So I need in" value={part} onChange={(e) => setAsked(Number(e.target.value))}>
          {open.map((i) => (
            <option key={i} value={i}>
              {marks.parts[i].name}
            </option>
          ))}
          {open.length > 1 && <option value={EVERYTHING}>Everything that is left</option>}
        </SelectField>
      </div>
      <div className="mt-3">
        <FormError error={error ?? plan.error} />
      </div>

      <div role="status">
        {mine.state === 'possible' ? (
          <p className="mt-4">
            <span className="font-display text-5xl font-extrabold tabular-nums">{atLeast(mine.percent)}%</span>{' '}
            <span className="text-lg wrap-anywhere">
              in {name}
              {outOf && `, which is ${atLeast((mine.percent * outOf) / 100, 1)} of ${outOf} marks`}
            </span>
          </p>
        ) : (
          <p className="mt-4 text-lg font-semibold">
            {mine.state === 'safe'
              ? `${target.letter} is already sure, whatever you get in ${name}.`
              : `${target.letter} is out of reach with ${name} alone.`}
          </p>
        )}
        {mine.state === 'possible' && isFinal && readiness != null && (
          <p className="mt-2 text-muted">
            Your readiness is {Math.round(readiness)} of 100 today
            {readiness < mine.percent
              ? `, so you still need about ${plural(atLeast(mine.percent - readiness), 'point')}.`
              : ', so you are on your way.'}
          </p>
        )}
      </div>

      {mine.state !== 'impossible' && (
        <div className="mt-4 flex flex-wrap gap-3">
          {paper && (
            <Link to={`/courses/${course.id}/tests?paper=${paper}`} className={buttonClass()}>
              Practise: {paperNames[paper].toLowerCase()}
            </Link>
          )}
          {isFinal &&
            mine.state === 'possible' &&
            (course.target_grade === goal ? (
              <p className="flex min-h-11 items-center font-semibold">Your study plan aims for {goal}%.</p>
            ) : (
              <Button variant="secondary" busy={plan.isPending} onClick={makeGoal}>
                Aim for {goal}% in my study plan
              </Button>
            ))}
        </div>
      )}

      <table className="mt-5 w-full text-left tabular-nums">
        <caption className="sr-only">What each grade needs in {name}</caption>
        <thead className="text-sm text-muted">
          <tr>
            <th className="py-2 pr-4 font-semibold">Grade</th>
            <th className="py-2 pr-4 font-semibold">From</th>
            <th className="py-2 text-right font-semibold">You need</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line border-t border-line">
          {needs.map(({ band, need }) => (
            <tr key={band.letter} className={band === target ? 'bg-mark/30 font-semibold' : undefined}>
              <th scope="row" className="py-1.5 pr-4 pl-2 font-semibold">
                {band.letter}
              </th>
              <td className="py-1.5 pr-4">{band.lowest}%</td>
              <td className="py-1.5 pr-2 text-right">{words(need)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {part !== EVERYTHING && open.length > 1 && (
        <p className="mt-3 text-sm text-muted">The other open work counts as the sliders show.</p>
      )}
      {rules.passes_apart && marks.lab_credits > 0 && (
        <p className="mt-1 text-sm text-muted">Theory and lab must each be passed, so a low grade can need more than its total.</p>
      )}
    </section>
  )
}

const words = (need: Needed) =>
  need.state === 'safe' ? 'Already sure' : need.state === 'impossible' ? 'Out of reach' : `${atLeast(need.percent)}%`
