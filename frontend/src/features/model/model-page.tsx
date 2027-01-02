import { useState } from 'react'

import { Button } from '../../components/ui/button'
import { SelectField } from '../../components/ui/field'
import { FormError, LoadError, Loading } from '../../components/ui/states'
import type { ModelPageData, TrainingRun } from '../../lib/api'
import { formatShortDay } from '../../lib/dates'
import { useAllow, useModel, usePractice } from './queries'
import { TrainingResult } from './training-result'
import { percent, tooHopeful } from './words'

const card = 'mt-6 rounded-2xl border border-line bg-surface p-5 sm:p-6'
const number = (n: number) => n.toLocaleString('en')

export function ModelPage() {
  const model = useModel()
  if (model.error) return <LoadError error={model.error} onRetry={() => model.refetch()} />
  if (!model.data) return <Loading label="Loading the model…" />
  const data = model.data
  return (
    <>
      <h1 className="text-4xl font-extrabold tracking-tight">How the AI model learns</h1>
      <p className="mt-2 max-w-prose text-muted">
        Your mastery estimates do not come from Gemini. They come from a prediction model that we trained for this app,
        and it keeps learning from the students who allow it.
      </p>
      <InUse data={data} />
      <Students data={data} />
      {data.test && <RealTest test={data.test} />}
      <Practice last={data.practice} ready={data.base != null} />
      <ExamModel />
    </>
  )
}

function InUse({ data }: { data: ModelPageData }) {
  return (
    <section aria-labelledby="in-use" className={card}>
      <h2 id="in-use" className="text-2xl font-bold">
        In use now
      </h2>
      {data.base == null ? (
        <p className="mt-2">The prediction service does not answer at the moment. Your last estimates stay.</p>
      ) : (
        <>
          <p className="mt-2 text-lg wrap-anywhere">
            <strong>{data.base}</strong>
            {data.learned_from
              ? `, which then learned from ${data.learned_from} students of this app`
              : ', as it was trained on public data'}
          </p>
          <p className="mt-1 max-w-prose text-muted">
            It started with 1,654,488 answers of 6,314 school students. On 1,785 others it told a right answer from a
            wrong one {percent(data.metrics.roc_auc ?? 0)} of the time. Guessing gives 50%.
          </p>
        </>
      )}
    </section>
  )
}

function Progress({ label, have, need }: { label: string; have: number; need: number }) {
  return (
    <div>
      <p className="flex justify-between gap-4">
        <span>{label}</span>
        <span className="font-semibold tabular-nums">
          {number(have)} of {number(need)}
        </span>
      </p>
      <progress
        aria-label={label}
        value={Math.min(have, need)}
        max={need}
        className="mt-1 h-3 w-full overflow-hidden rounded-full bg-page accent-brand [&::-moz-progress-bar]:bg-brand [&::-webkit-progress-bar]:bg-page [&::-webkit-progress-value]:bg-brand"
      />
    </div>
  )
}

function Students({ data }: { data: ModelPageData }) {
  const allow = useAllow()
  const enough = data.students >= data.students_needed && data.answers >= data.answers_needed
  const last = data.runs.find((r) => r.status === 'finished' && r.result)
  return (
    <section aria-labelledby="students" className={card}>
      <h2 id="students" className="text-2xl font-bold">
        Learning from students of this app
      </h2>
      <p className="mt-2 max-w-prose">
        {enough
          ? 'There are enough answers. The model trains again by itself whenever a tenth more have come in.'
          : 'The model trains by itself as soon as enough students share their answers.'}{' '}
        A new version is used only if it is better for students it has not seen. Then everyone’s estimates are updated.
      </p>
      <div className="mt-4 grid max-w-2xl gap-4 sm:grid-cols-2">
        <Progress label="Students who share" have={data.students} need={data.students_needed} />
        <Progress label="Their answers" have={data.answers} need={data.answers_needed} />
      </div>

      <div className="mt-6 max-w-prose">
        <FormError error={allow.error} />
        <label className="flex min-h-11 items-start gap-3">
          <input
            type="checkbox"
            className="mt-1 size-5 shrink-0 accent-brand"
            checked={allow.isPending ? allow.variables : data.allowed}
            disabled={allow.isPending}
            aria-describedby="share-hint"
            onChange={(event) => allow.mutate(event.target.checked)}
          />
          <span className="font-semibold">Let the model learn from my answers</span>
        </label>
        <p id="share-hint" className="text-muted">
          {data.allowed && `You share ${number(data.own_answers)} ${data.own_answers === 1 ? 'answer' : 'answers'}. `}
          Only whether an answer was right, its time, format and level are copied. Your name, the questions and your
          words are not. Turn it off to delete the copies, and the next training forgets them.
        </p>
      </div>

      {last ? (
        <>
          <h3 className="mt-6 text-xl font-bold">The last training</h3>
          <p className="mt-1">
            {formatShortDay(last.created_at)}, with {number(last.answers)} answers of {last.students} students.{' '}
            <strong>{last.used ? 'It was better, so it is used.' : 'It was not clearly better, so it is not used.'}</strong>
          </p>
          <TrainingResult run={last} />
        </>
      ) : (
        <p className="mt-6 font-semibold">It has not trained on students of this app yet.</p>
      )}
      {data.runs.length > 1 && <Runs runs={data.runs} />}
    </section>
  )
}

const outcome = (run: TrainingRun) => {
  if (run.status === 'running') return 'Running'
  if (run.status === 'failed') return 'Did not finish'
  if (!run.result) return 'Too few answers left, so the first model is used'
  return run.used ? 'Better, used' : 'Not clearly better, not used'
}

function Runs({ runs }: { runs: TrainingRun[] }) {
  return (
    <table className="mt-6 w-full max-w-2xl text-left tabular-nums">
      <caption className="pb-1 text-left font-semibold">All trainings</caption>
      <thead className="text-sm text-muted">
        <tr>
          <th className="py-1 pr-3 font-semibold">Day</th>
          <th className="py-1 pr-3 font-semibold">Students</th>
          <th className="py-1 pr-3 font-semibold">Answers</th>
          <th className="py-1 font-semibold">Result</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-line border-t border-line">
        {runs.map((r) => (
          <tr key={r.id}>
            <td className="py-1.5 pr-3">{formatShortDay(r.created_at)}</td>
            <td className="py-1.5 pr-3">{r.students}</td>
            <td className="py-1.5 pr-3">{number(r.answers)}</td>
            <td className="py-1.5">{outcome(r)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function RealTest({ test }: { test: NonNullable<ModelPageData['test']> }) {
  const { happened } = test.before
  const rows = [{ students: 0, ...test.before }, ...test.steps]
  return (
    <section aria-labelledby="real" className={card}>
      <h2 id="real" className="text-2xl font-bold">
        Does learning from students help?
      </h2>
      <p className="mt-2 max-w-prose">
        Yes. We tried the same training with real answers of a university database course. The model learned from one
        group of students and was then tested on {test.tested_students} others, with {number(test.tested_answers)}{' '}
        answers.
      </p>
      <table className="mt-4 w-full max-w-2xl text-left tabular-nums">
        <thead className="text-sm text-muted">
          <tr>
            <th className="py-1 pr-3 align-bottom font-semibold">It learned from</th>
            <th className="py-1 pr-3 text-right align-bottom font-semibold">Tells right from wrong</th>
            <th className="py-1 text-right align-bottom font-semibold">Its estimates were</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line border-t border-line">
          {rows.map((r) => (
            <tr key={r.students}>
              <th scope="row" className="py-2 pr-3 font-normal">
                {r.students ? `${r.students} students` : 'Nobody yet'}
              </th>
              <td className="py-2 pr-3 text-right">{percent(r.roc_auc)}</td>
              <td className="py-2 text-right">{tooHopeful({ expected: r.expected, happened })}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-3 max-w-prose text-sm text-muted">
        This is one course, so the gain in this app can be smaller. What was learned in this test is not used for you.
      </p>
    </section>
  )
}

const sizes = { 15: '15 students', 60: '60 students', 150: '150 students' } as const

function Practice({ last, ready }: { last: TrainingRun | null; ready: boolean }) {
  const [size, setSize] = useState<keyof typeof sizes>(60)
  const practice = usePractice()
  const running = practice.isPending || last?.status === 'running'
  return (
    <section aria-labelledby="practice" className={card}>
      <h2 id="practice" className="text-2xl font-bold">
        Watch a training
      </h2>
      <p className="mt-2 max-w-prose">
        This trains the model now, on this server, with a <strong>made-up class</strong>. It shows how the training
        works. The result is never used for a student.
      </p>
      <div className="mt-4 flex flex-wrap items-end gap-4">
        <SelectField
          label="Made-up class"
          value={size}
          onChange={(e) => setSize(Number(e.target.value) as keyof typeof sizes)}
        >
          {Object.entries(sizes).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </SelectField>
        <Button busy={running} disabled={!ready} onClick={() => practice.mutate(size)}>
          {running ? 'Training…' : 'Train now'}
        </Button>
      </div>
      <div className="mt-3">
        <FormError error={practice.error} />
      </div>
      <div role="status">
        {running ? (
          <p className="mt-2">Learning from the class and testing on students who were left out…</p>
        ) : last?.status === 'failed' ? (
          <p className="mt-2">The last one did not finish. Try again.</p>
        ) : (
          last?.result && (
            <p className="mt-2">
              Learned from {number(last.answers)} made-up answers of {last.students} made-up students.{' '}
              <strong>
                {last.result.better
                  ? 'The new version is better by more than chance, so with real students it would be used.'
                  : 'The new version is not clearly better, so with real students it would not be used.'}
              </strong>
            </p>
          )
        )}
      </div>
      {!running && last?.result && <TrainingResult run={last} />}
    </section>
  )
}

function ExamModel() {
  return (
    <section id="exam" aria-labelledby="exam-model" className={card}>
      <h2 id="exam-model" className="text-2xl font-bold">
        A second model predicts your final exam
      </h2>
      <p className="mt-2 max-w-prose">
        It reads your marks so far and predicts the mark of the final. You find it in each course under Marks and grade,
        once two marks are saved.
      </p>
      <p className="mt-2 max-w-prose">
        It learned from real exams of 4,633 students of the Open University in the United Kingdom. In a test with 889 of
        them it was 12 points off on average. Taking a student’s average so far as the prediction was 18 points off.
      </p>
      <p className="mt-2 max-w-prose text-sm text-muted">
        Those are two courses of one university, so an exam elsewhere can differ. On a course it had never seen, it was
        13 to 16 points off. Data:{' '}
        <a
          href="https://github.com/jakubkuzilek/oulad"
          target="_blank"
          rel="noreferrer"
          className="font-semibold text-brand underline"
        >
          OULAD, Kuzilek, Hlosta and Zdrahal, 2017
        </a>
        , CC BY 4.0.
      </p>
    </section>
  )
}
