import type { FormEvent } from 'react'
import { useState } from 'react'
import { Link } from 'react-router'

import { Passage } from '../../components/passage'
import { Button, buttonClass } from '../../components/ui/button'
import { TextArea } from '../../components/ui/field'
import { FormError, LoadError, Loading } from '../../components/ui/states'
import type { MarkedQuestion } from '../../lib/api'
import { formText } from '../../lib/form'
import { levelNames, percent, plural } from './names'
import { useResult, useReview } from './queries'

const WEAK = 60

export function Result({ courseId, testId }: { courseId: string; testId: string }) {
  const result = useResult(testId)
  if (result.error) return <LoadError error={result.error} onRetry={() => result.refetch()} />
  if (!result.data) return <Loading label="Loading your result…" />
  const { assessment, topics, questions, estimated } = result.data
  if (!questions.length) return <p>You stopped before answering a question, so there is no result.</p>
  const marks = assessment.marks ?? 0
  const max = assessment.max_marks ?? 0
  const weak = topics.filter((t) => percent(t.marks, t.max_marks) < WEAK)
  const mistakes = [...new Set(questions.map((q) => q.misconception).filter((m): m is string => Boolean(m)))]

  return (
    <div className="max-w-3xl space-y-10">
      <section>
        <p className="font-display text-5xl font-extrabold">{percent(marks, max)}%</p>
        <p className="mt-2 text-lg">
          {marks} of {plural(max, 'mark')}
        </p>
        {assessment.paper && (
          <p className="mt-2">
            <Link to={`/courses/${courseId}/marks`} className="font-semibold text-brand underline">
              See what this would do to your grade
            </Link>
          </p>
        )}
        {estimated && (
          <p className="mt-2 max-w-prose text-muted">
            Written answers were marked by AI, so this result is an estimate. You can have each of
            those marks checked again.
          </p>
        )}
      </section>

      <section>
        <h2 className="mb-3 text-2xl font-bold">By topic</h2>
        <ul className="space-y-4">
          {topics.map((t) => (
            <li key={t.topic_id}>
              <div className="flex justify-between gap-4">
                <span className="font-semibold wrap-anywhere">{t.name}</span>
                <span className="shrink-0">
                  {t.marks} of {t.max_marks}
                </span>
              </div>
              <div aria-hidden className="mt-1 h-2 overflow-hidden rounded-full bg-line">
                <div className="h-full bg-brand" style={{ width: `${percent(t.marks, t.max_marks)}%` }} />
              </div>
            </li>
          ))}
        </ul>
      </section>

      {mistakes.length > 0 && (
        <section>
          <h2 className="mb-3 text-2xl font-bold">Mistaken ideas to clear up</h2>
          <ul className="list-disc space-y-1 pl-5">
            {mistakes.map((m) => (
              <li key={m}>{m}</li>
            ))}
          </ul>
        </section>
      )}

      {marks < max && (
        <p>
          What you got wrong is now in your{' '}
          <Link to={`/courses/${courseId}/review`} className="font-semibold text-brand underline">
            review cards
          </Link>
          , so you can practise it until it sticks.
        </p>
      )}

      {weak.length > 0 && (
        <section>
          <h2 className="mb-3 text-2xl font-bold">Revise next</h2>
          <ul className="space-y-3">
            {weak.map((t) => (
              <li key={t.topic_id} className="flex flex-wrap items-center justify-between gap-3">
                <span className="font-semibold wrap-anywhere">{t.name}</span>
                <span className="flex flex-wrap gap-3">
                  <Link to={`/courses/${courseId}/assistant?topic=${t.topic_id}`} className={buttonClass('quiet')}>
                    Ask about it
                  </Link>
                  <Link to={`/courses/${courseId}/tests?topic=${t.topic_id}`} className={buttonClass('secondary')}>
                    Practise
                  </Link>
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section>
        <h2 className="mb-3 text-2xl font-bold">Your answers</h2>
        <ol className="space-y-6">
          {questions.map((q) => (
            <li key={q.item_id} className="rounded-2xl border border-line bg-surface p-6">
              <p className="text-lg font-semibold whitespace-pre-wrap wrap-anywhere">
                {q.position}. {q.body}
              </p>
              <p className="mt-1 text-sm text-muted">
                {q.topic} · {levelNames[q.level]}
              </p>
              <p className="mt-3 whitespace-pre-wrap wrap-anywhere">
                <span className="font-semibold">Your answer: </span>
                {shown(q) || 'none'}
              </p>
              <div className="mt-4 border-t border-line pt-4">
                <Feedback courseId={courseId} testId={testId} question={q} canReview />
              </div>
            </li>
          ))}
        </ol>
      </section>
    </div>
  )
}

function shown(q: MarkedQuestion) {
  if (!q.answer) return ''
  if (q.type === 'mcq') return q.options[Number(q.answer)]
  return q.type === 'true_false' ? words(q.answer) : q.answer
}

const words = (key: string) => ({ true: 'True', false: 'False' })[key] ?? key

type FeedbackProps = { courseId: string; testId: string; question: MarkedQuestion; canReview?: boolean }

export function Feedback({ courseId, testId, question: q, canReview }: FeedbackProps) {
  const full = q.marks === q.max_marks
  const verdict = full ? 'Right' : q.marked_by === 'empty' ? 'Not answered' : q.marks > 0 ? 'Partly right' : 'Not right'
  return (
    <div className="space-y-3">
      <p className="text-lg font-bold">
        {verdict}: {q.marks} of {plural(q.max_marks, 'mark')}
        {q.marked_by === 'ai' && <span className="font-normal text-muted"> (AI estimate)</span>}
      </p>
      {q.confidence === 'low' && <p>The marker was not sure about this mark. Check it yourself.</p>}
      {q.misconception && (
        <p className="wrap-anywhere">
          <span className="font-semibold">The mistake behind it: </span>
          {q.misconception}
        </p>
      )}
      {q.feedback && <p className="whitespace-pre-wrap wrap-anywhere">{q.feedback}</p>}
      {q.points.length > 0 && (
        <ul className="divide-y divide-line">
          {q.points.map((p, i) => (
            <li key={i} className="flex gap-4 py-2">
              <span className="w-8 shrink-0 font-semibold tabular-nums">{p.marks}</span>
              <span className="wrap-anywhere">
                {p.point}
                {p.evidence && <span className="block text-sm text-muted">You wrote: “{p.evidence}”</span>}
              </span>
            </li>
          ))}
        </ul>
      )}
      {q.correct_answer && !full && (
        <p className="wrap-anywhere">
          <span className="font-semibold">Right answer: </span>
          {words(q.correct_answer)}
        </p>
      )}
      <p className="whitespace-pre-wrap wrap-anywhere">
        {!q.correct_answer && <span className="font-semibold">Model answer: </span>}
        {q.explanation}
      </p>
      {q.source && <Passage courseId={courseId} passage={q.source} />}
      {q.review ? (
        <p className="text-muted">
          Checked again: {q.review.old_marks} before, {q.review.new_marks} now.
        </p>
      ) : (
        canReview && q.marked_by === 'ai' && <Review testId={testId} answerId={q.answer_id} />
      )}
    </div>
  )
}

function Review({ testId, answerId }: { testId: string; answerId: string }) {
  const [open, setOpen] = useState(false)
  const review = useReview(testId, () => setOpen(false))
  if (!open)
    return (
      <Button variant="quiet" className="-ml-4" onClick={() => setOpen(true)}>
        I disagree with this mark
      </Button>
    )
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    review.mutate({ answerId, reason: formText(new FormData(event.currentTarget), 'reason') })
  }
  return (
    <form onSubmit={submit} className="space-y-3">
      <FormError error={review.error} />
      <TextArea
        label="Why should the mark be different?"
        name="reason"
        required
        maxLength={1000}
        hint="It is marked again once. The mark can go up or down."
      />
      <div className="flex gap-3">
        <Button type="submit" busy={review.isPending}>
          Mark again
        </Button>
        <Button variant="quiet" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
    </form>
  )
}
