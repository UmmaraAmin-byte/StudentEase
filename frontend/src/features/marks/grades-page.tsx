import { useState } from 'react'
import { Link } from 'react-router'

import { Button, buttonClass } from '../../components/ui/button'
import { Dialog } from '../../components/ui/dialog'
import { Empty, FormError, LoadError, Loading } from '../../components/ui/states'
import type { Grading } from '../../lib/api'
import { useSemesters } from '../semesters/queries'
import { counted, type CourseGrade, nextSteps, useCourseGrades } from './course-grades'
import { atLeast, creditsOf, gpa, neededGpa, shown } from './grades'
import { useSaveMarks } from './queries'
import { DegreeForm } from './degree-form'
import { ScaleForm } from './scale-form'

const two = (n: number | null) => (n == null ? '–' : n.toFixed(2))

const SOURCES = [
  ['Grades and grade points, November 2021', 'http://ww2.comsats.edu.pk/qec/downloads/Notification4304.pdf'],
  ['What exams and labs count, December 2020', 'http://ww2.comsats.edu.pk/qec/downloads/Notification%202321%20CUI%20Revised%20Criteria.pdf'],
]

export function GradesPage() {
  const semesters = useSemesters()
  const { error, retry, rules, grades } = useCourseGrades()
  const [open, setOpen] = useState<'degree' | 'scale' | null>(null)
  if (error) return <LoadError error={error} onRetry={retry} />
  if (semesters.error) return <LoadError error={semesters.error} onRetry={() => semesters.refetch()} />
  if (!grades || !semesters.data) return <Loading label="Loading your grades…" />

  const before = rules.earlier.map((s) => ({ credits: s.credits, points: s.gpa }))
  const done = [...before, ...counted(grades)]
  const cgpa = gpa(done)
  const credits = creditsOf(done)
  const need =
    rules.target_cgpa != null && rules.degree_credits
      ? neededGpa(rules.target_cgpa, done, rules.degree_credits)
      : null
  const most = rules.bands[0].points

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-4xl font-extrabold tracking-tight">Grades</h1>
        <div className="flex flex-wrap gap-3">
          <Button variant="secondary" onClick={() => setOpen('degree')}>
            Earlier semesters and goal
          </Button>
          <Button variant="secondary" onClick={() => setOpen('scale')}>
            Grading scale
          </Button>
        </div>
      </div>

      <section aria-labelledby="cgpa" className="mt-6 rounded-2xl border border-line bg-surface p-5 sm:p-6">
        <h2 id="cgpa" className="text-2xl font-bold">
          Your CGPA
        </h2>
        <p className="mt-2">
          <span className="font-display text-6xl font-extrabold tabular-nums">
            <span className="marked">{two(cgpa)}</span>
          </span>{' '}
          <span className="text-lg text-muted">
            over {credits} {rules.degree_credits ? `of ${rules.degree_credits} ` : ''}credit hours, with the grades you are heading for
          </span>
        </p>
        {before.length > 0 && (
          <p className="mt-2 text-muted">
            It was {two(gpa(before))} after {before.length} earlier {before.length === 1 ? 'semester' : 'semesters'}.
          </p>
        )}
        {need != null && (
          <p className="mt-3 text-lg">
            {need > most
              ? `A CGPA of ${two(rules.target_cgpa)} is out of reach: every course that is left would need more than ${two(most)}.`
              : need <= 0
                ? `A CGPA of ${two(rules.target_cgpa)} is already sure.`
                : `For a CGPA of ${two(rules.target_cgpa)} you need ${two(atLeast(need, 2))} on average in the ${rules.degree_credits! - credits} credit hours that are left.`}
          </p>
        )}
        {rules.target_cgpa == null && (
          <p className="mt-3 text-muted">Add a goal to see what the rest of your degree needs.</p>
        )}
      </section>

      {grades.length === 0 && (
        <div className="mt-8">
          <Empty title="No courses yet">
            <p className="mb-5">Add a semester and its courses, then enter your marks.</p>
            <Link to="/semesters" className={buttonClass()}>
              Go to semesters
            </Link>
          </Empty>
        </div>
      )}
      {semesters.data.map((s) => {
        const own = grades.filter((g) => g.course.semester_id === s.id)
        return own.length ? <Term key={s.id} name={s.name} grades={own} rules={rules} /> : null
      })}

      <section aria-labelledby="rules" className="mt-10 max-w-prose text-muted">
        <h2 id="rules" className="text-lg font-bold text-ink">
          How this is worked out
        </h2>
        <p className="mt-1">
          GPA is the sum of credit hours times grade points, divided by the credit hours. CGPA does the same over
          all semesters. The scale is the one of {rules.name}
          {rules.saved ? '' : ', which everyone starts with. Change it if you study somewhere else'}. If you
          repeated a course, count it the way your transcript does.
        </p>
        <p className="mt-2">
          COMSATS rules for students admitted from Fall 2021:{' '}
          {SOURCES.map(([name, url], i) => (
            <span key={url}>
              {i > 0 && ' and '}
              <a href={url} target="_blank" rel="noreferrer" className="font-semibold text-brand underline">
                {name}
              </a>
            </span>
          ))}
          .
        </p>
      </section>

      <Dialog open={open === 'degree'} onClose={() => setOpen(null)} title="Earlier semesters and goal">
        <DegreeForm rules={rules} onSaved={() => setOpen(null)} />
      </Dialog>
      <Dialog open={open === 'scale'} onClose={() => setOpen(null)} title="Grading scale">
        <ScaleForm rules={rules} onSaved={() => setOpen(null)} />
      </Dialog>
    </>
  )
}

function Term({ name, grades, rules }: { name: string; grades: CourseGrade[]; rules: Grading }) {
  const save = useSaveMarks()
  const now = gpa(counted(grades))
  const steps = nextSteps(grades, rules)
  const left = grades.filter((g) => !g.band).length
  return (
    <section aria-label={name} className="mt-10">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-x-6">
        <h2 className="text-2xl font-bold wrap-anywhere">{name}</h2>
        <p className="text-lg">
          GPA <strong className="font-display text-2xl tabular-nums">{two(now)}</strong>
        </p>
      </div>
      <FormError error={save.error} />
      <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
        {grades.map((g) => (
          <li key={g.course.id} className="flex flex-wrap items-center gap-x-6 gap-y-2 px-5 py-4">
            <div className="min-w-44 flex-1">
              <Link
                to={`/courses/${g.course.id}/marks`}
                className="font-semibold text-brand underline-offset-4 wrap-anywhere hover:underline"
              >
                {g.course.title}
              </Link>
              <p className="text-sm text-muted">
                {g.credits} credit hours
                {g.marks.lab_credits > 0 && ` with lab`}
                {g.total != null && `, heading for ${shown(g.total)} of 100`}
                {!g.band && ', no marks yet'}
              </p>
            </div>
            <select
              aria-label={`Grade in ${g.course.title}`}
              value={g.marks.final_grade ?? ''}
              disabled={save.isPending}
              onChange={(e) => save.mutate({ ...g.marks, final_grade: e.target.value || null })}
              className="min-h-11 rounded-lg border border-field bg-surface px-3 text-base"
            >
              <option value="">{g.band && g.total != null ? `From marks: ${g.band.letter}` : 'From marks'}</option>
              {rules.bands.map((b) => (
                <option key={b.letter} value={b.letter}>
                  Final: {b.letter}
                </option>
              ))}
            </select>
            <span className="w-12 text-right text-lg font-semibold tabular-nums">{g.band ? g.band.points.toFixed(2) : '–'}</span>
          </li>
        ))}
      </ul>
      {left > 0 && <p className="mt-2 text-sm text-muted">Courses without marks are not counted yet.</p>}
      {steps.length > 0 && (
        <div className="mt-5">
          <h3 className="text-lg font-bold">Where a few more marks change the most</h3>
          <ol className="mt-2 space-y-2">
            {steps.slice(0, 3).map((s) => (
              <li key={s.course.id} className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1">
                <span className="wrap-anywhere">
                  <strong>{shown(Math.max(0.1, atLeast(s.missing, 1)))} more of 100</strong> make a {s.better.letter} in {s.course.title}, and your
                  GPA {two(now! + s.gain)}
                </span>
                <Link to={`/courses/${s.course.id}/marks`} className="font-semibold text-brand underline">
                  See how<span className="sr-only"> in {s.course.title}</span>
                </Link>
              </li>
            ))}
          </ol>
        </div>
      )}
    </section>
  )
}
