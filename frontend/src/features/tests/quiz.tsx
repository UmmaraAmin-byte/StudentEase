import { useMutation, useQueryClient } from '@tanstack/react-query'
import type { FormEvent } from 'react'
import { useEffect, useRef, useState } from 'react'

import { Button } from '../../components/ui/button'
import { FormError, LoadError, Loading } from '../../components/ui/states'
import type { AssessmentDetail, MarkedQuestion } from '../../lib/api'
import { levelNames } from './names'
import { saveAnswer, useNextQuestion, useSubmit } from './queries'
import { QuestionField } from './question'
import { Feedback } from './result'

/** One question at a time. Each answer is marked at once. */
export function Quiz({ courseId, test }: { courseId: string; test: AssessmentDetail }) {
  const queries = useQueryClient()
  const next = useNextQuestion(test.id)
  const stop = useSubmit(test.id)
  const [text, setText] = useState('')
  const [marked, setMarked] = useState<MarkedQuestion | null>(null)
  const [finished, setFinished] = useState(false)
  const shownAt = useRef(0)
  const feedback = useRef<HTMLDivElement>(null)
  const question = next.data?.question
  const over = next.data !== undefined && !question

  useEffect(() => {
    shownAt.current = performance.now()
  }, [question?.item_id])
  useEffect(() => {
    if (marked) feedback.current?.focus()
  }, [marked])
  const finish = () => queries.invalidateQueries({ queryKey: ['test', test.id] })
  useEffect(() => {
    if (over) void queries.invalidateQueries({ queryKey: ['test', test.id] })
  }, [over, queries, test.id])

  const save = useMutation({
    mutationFn: (answer: string) =>
      saveAnswer(test.id, question!.item_id, answer, performance.now() - shownAt.current),
    onSuccess: (saved) => {
      setMarked(saved.marked)
      setFinished(saved.finished)
    },
  })

  async function goOn() {
    if (finished) return finish()
    await next.refetch()
    setMarked(null)
    setText('')
  }

  if (next.error) return <LoadError error={next.error} onRetry={() => next.refetch()} />
  if (!question) return <Loading label="Choosing a question…" />

  function submit(event: FormEvent) {
    event.preventDefault()
    if (text.trim()) save.mutate(text)
  }

  return (
    <div className="max-w-2xl">
      <p className="mb-4 text-muted">
        Question {question.position} of {test.question_count} · {levelNames[question.level]}
      </p>
      <form onSubmit={submit} className="rounded-2xl border border-line bg-surface p-6">
        <QuestionField
          key={question.item_id}
          question={question}
          value={text}
          onChange={setText}
          disabled={marked !== null || save.isPending}
        />
        {!marked && (
          <div className="mt-6 flex flex-wrap gap-3">
            <Button type="submit" busy={save.isPending} disabled={!text.trim()}>
              Check answer
            </Button>
            <Button variant="quiet" disabled={save.isPending} onClick={() => save.mutate('')}>
              I don’t know
            </Button>
          </div>
        )}
        <div className="mt-4">
          <FormError error={save.error ?? stop.error} />
        </div>
      </form>
      {marked && (
        <div ref={feedback} tabIndex={-1} className="mt-6 rounded-2xl border border-line bg-surface p-6 outline-none">
          <Feedback courseId={courseId} testId={test.id} question={marked} />
          <Button className="mt-6" busy={next.isFetching} onClick={goOn}>
            {finished ? 'See result' : 'Next question'}
          </Button>
        </div>
      )}
      {!finished && (
        <Button variant="quiet" className="mt-4 -ml-4" busy={stop.isPending} onClick={() => stop.mutate()}>
          Stop and see the result
        </Button>
      )}
    </div>
  )
}
