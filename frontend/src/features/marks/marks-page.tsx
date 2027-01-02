import { useState } from 'react'
import { Link, useParams } from 'react-router'

import { Button, buttonClass } from '../../components/ui/button'
import { Dialog } from '../../components/ui/dialog'
import { FormError, LoadError, Loading } from '../../components/ui/states'
import type { Assessment, Course, CourseMarks, ExamPrediction, Grading, Readiness } from '../../lib/api'
import { useCourse } from '../courses/queries'
import { useReadiness } from '../progress/queries'
import { useTests } from '../tests/queries'
import { estimator, gains, guessOf } from './estimates'
import { ExamForecast } from './exam-forecast'
import { isLab, pieces, result, shown, standing } from './grades'
import { Need } from './need'
import { useExamPrediction, useGrading, useMarks, useSaveMarks } from './queries'
import { MarksTable } from './marks-table'
import { SchemeForm } from './scheme-form'

export function MarksPage() {
  const { courseId = '' } = useParams()
  const all = {
    course: useCourse(courseId),
    marks: useMarks(courseId),
    rules: useGrading(),
    tests: useTests(courseId),
    readiness: useReadiness(courseId),
    exam: useExamPrediction(courseId),
  }
  const failed = Object.values(all).find((q) => q.error)
  if (failed?.error)
    return (
      <LoadError error={failed.error} onRetry={() => Object.values(all).forEach((q) => q.error && q.refetch())} />
    )
  if (!all.course.data || !all.marks.data || !all.rules.data || !all.tests.data || all.readiness.data === undefined || all.exam.data === undefined)
    return <Loading label="Loading your marks…" />
  return (
    <Calculator
      key={courseId}
      course={all.course.data}
      saved={all.marks.data}
      rules={all.rules.data}
      tests={all.tests.data}
      readiness={all.readiness.data}
      exam={all.exam.data}
    />
  )
}

type Props = { course: Course; saved: CourseMarks; rules: Grading; tests: Assessment[]; readiness: Readiness | null; exam: ExamPrediction | null }

function Calculator({ course, saved, rules, tests, readiness, exam }: Props) {
  // What is typed counts at once. It is kept when the student saves.
  const [draft, setDraft] = useState<CourseMarks | null>(null)
  const [tried, setTried] = useState<Record<number, number>>({})
  const [editing, setEditing] = useState(false)
  const save = useSaveMarks(() => setDraft(null))
  const choose = useSaveMarks()
  const marks = draft ?? saved
  const all = pieces(marks)
  const estimate = estimator(all, tests, readiness?.score ?? null, exam?.mark)
  const guess = guessOf(estimate, tried)
  const { earned, lost, open } = standing(all)
  const expected = result(all, guess, rules)
  const best = result(all, () => 100, rules)
  const finalPoints = all.filter((p) => p.kind === 'final' && p.percent == null).reduce((n, p) => n + p.points, 0)
  const openParts = marks.parts.flatMap((part, i) => {
    const piece = all.find((p) => p.part === i && p.percent == null)
    return piece ? [{ part, piece, i }] : []
  })

  return (
    <>
      <Link to={`/courses/${course.id}`} className="font-semibold text-brand underline wrap-anywhere">
        Back to {course.title}
      </Link>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-4xl font-extrabold tracking-tight">Marks and grade</h1>
        <Button variant="secondary" disabled={draft !== null} onClick={() => setEditing(true)}>
          Change the marking scheme
        </Button>
      </div>
      <p className="mt-2 max-w-prose text-muted">
        {rules.name}, {marks.theory_credits + marks.lab_credits} credit hours
        {marks.lab_credits > 0 && `, of which ${marks.lab_credits} in the lab. The lab counts ${shown(marks.lab_share)}%`}.
      </p>

      <section aria-labelledby="stand" className="mt-6 rounded-2xl border border-line bg-surface p-5 sm:p-6">
        <h2 id="stand" className="text-2xl font-bold">
          {open > 0 ? 'Where you are heading' : 'Your result'}
        </h2>
        <div className="mt-3 flex flex-wrap items-center gap-x-8 gap-y-4">
          <p className="font-display text-6xl font-extrabold">
            <span className="marked">{expected.band.letter}</span>
          </p>
          <div className="min-w-0 flex-1 basis-72">
            <p className="text-lg">
              About <strong>{shown(expected.total)} of 100</strong>, which is {expected.band.points.toFixed(2)} grade points.
            </p>
            {expected.failed && (
              <p className="font-semibold text-danger">
                The {expected.failed} would be failed, and then the whole course is failed.
              </p>
            )}
            {open > 0 && !expected.failed && (
              <p className="text-muted">
                The best you can still get is {best.band.letter}, with {shown(best.total)} of 100.
              </p>
            )}
          </div>
        </div>
        <div aria-hidden className="mt-5 flex h-4 overflow-hidden rounded-full bg-page">
          <div className="bg-brand" style={{ width: `${earned}%` }} />
          <div className="bg-brand/30" style={{ width: `${open}%` }} />
          <div className="bg-field" style={{ width: `${lost}%` }} />
        </div>
        <dl className="mt-3 flex flex-wrap gap-x-8 gap-y-1">
          {[
            ['bg-brand', 'Earned', earned],
            ['bg-brand/30', 'Still open', open],
            ['bg-field', 'Lost', lost],
          ].map(([color, name, n]) => (
            <div key={name} className="flex items-center gap-2">
              <span aria-hidden className={`size-3 rounded-full ${color}`} />
              <dt className="text-muted">{name}</dt>
              <dd className="font-semibold tabular-nums">{shown(n as number)}</dd>
            </div>
          ))}
        </dl>
      </section>

      {exam && !draft && <ExamForecast exam={exam} />}

      {openParts.length > 0 && (
        <div className="mt-6 grid items-start gap-6 lg:grid-cols-2">
          <Need
            course={course}
            marks={marks}
            all={all}
            guess={guess}
            rules={rules}
            readiness={readiness?.score ?? null}
            onTarget={(target) =>
              draft ? setDraft({ ...draft, target }) : choose.mutate({ ...saved, target })
            }
            error={choose.error}
          />
          <section aria-labelledby="try" className="rounded-2xl border border-line bg-surface p-5 sm:p-6">
            <h2 id="try" className="text-2xl font-bold">
              What if?
            </h2>
            <p className="mt-1 text-muted">Move a slider, and every number on this page follows.</p>
            <ul className="mt-4 space-y-5">
              {openParts.map(({ part, piece, i }) => {
                const value = Math.round(guess(piece))
                const left = part.marks.filter((m) => m.got == null).length
                return (
                  <li key={i}>
                    <label className="block">
                      <span className="flex justify-between gap-4 font-semibold">
                        <span className="wrap-anywhere">
                          {part.name}
                          {part.marks.length > 1 && `, ${left} still open`}
                        </span>
                        <span className="tabular-nums">{value}%</span>
                      </span>
                      <input
                        type="range"
                        min={0}
                        max={100}
                        value={value}
                        onChange={(e) => setTried({ ...tried, [i]: Number(e.target.value) })}
                        className="h-11 w-full accent-brand"
                      />
                    </label>
                    <p className="-mt-2 text-sm text-muted">
                      {i in tried ? 'Your own choice' : `Now ${estimate(piece).source}`}
                    </p>
                  </li>
                )
              })}
            </ul>
            {Object.keys(tried).length > 0 && (
              <Button variant="quiet" className="mt-3 -ml-4" onClick={() => setTried({})}>
                Back to the estimates
              </Button>
            )}
          </section>
        </div>
      )}

      {finalPoints > 0 && readiness && (
        <Topics course={course} list={gains(readiness.parts, finalPoints)} />
      )}

      <section aria-labelledby="marks" className="mt-10">
        <h2 id="marks" className="text-2xl font-bold">
          Your marks
        </h2>
        <p className="mb-3 text-muted">Leave a field empty until the work is marked.</p>
        <MarksTable marks={marks} onChange={(parts) => setDraft({ ...marks, parts })} />
        <div className="mt-4">
          <FormError error={save.error} />
        </div>
        {draft && (
          <div className="sticky bottom-0 -mx-4 flex flex-wrap items-center gap-3 border-t border-line bg-page px-4 py-3">
            <Button busy={save.isPending} onClick={() => save.mutate(draft)}>
              Save marks
            </Button>
            <Button variant="quiet" onClick={() => setDraft(null)}>
              Undo changes
            </Button>
          </div>
        )}
      </section>

      <Dialog open={editing} onClose={() => setEditing(false)} title="Marking scheme">
        <SchemeForm
          marks={saved}
          labParts={rules.parts.filter((p) => isLab(p.kind))}
          theoryParts={rules.parts.filter((p) => !isLab(p.kind))}
          onSaved={() => {
            setTried({})
            setEditing(false)
          }}
        />
      </Dialog>
    </>
  )
}

const MOST = 5

function Topics({ course, list }: { course: Course; list: ReturnType<typeof gains> }) {
  if (!list.length) return null
  return (
    <section aria-labelledby="topics" className="mt-10">
      <h2 id="topics" className="text-2xl font-bold">
        Where the marks are in your final
      </h2>
      <p className="max-w-prose text-muted">
        Worked out from your own answers and from what each topic counts in the exam.
      </p>
      <ol className="mt-3 divide-y divide-line rounded-2xl border border-line bg-surface">
        {list.slice(0, MOST).map((t) => (
          <li key={t.topic_id} className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 px-5 py-3">
            <span className="min-w-40 flex-1">
              <span className="block font-semibold wrap-anywhere">{t.name}</span>
              <span className="text-muted">
                {t.marks == null
                  ? 'Not enough answers yet to know'
                  : `Up to ${shown(t.marks)} more of your 100 course marks`}
              </span>
            </span>
            <Link to={`/courses/${course.id}/tests?topic=${t.topic_id}`} className={buttonClass('secondary')}>
              Practise<span className="sr-only"> {t.name}</span>
            </Link>
          </li>
        ))}
      </ol>
    </section>
  )
}
