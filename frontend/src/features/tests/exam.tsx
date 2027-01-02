import { useCallback, useEffect, useRef, useState } from 'react'

import { Button } from '../../components/ui/button'
import { ConfirmDialog } from '../../components/ui/dialog'
import { FormError } from '../../components/ui/states'
import { ApiError, type AssessmentDetail, type Question, type QuestionType } from '../../lib/api'
import { cn } from '../../lib/cn'
import { clock, plural, typeNames } from './names'
import { saveAnswer, useSubmit } from './queries'
import { QuestionField } from './question'

const WAIT = 1000

/** Keeps answers on the server as the student writes. Saves run one after another, so an older
 * text can never replace a newer one. */
function useAutosave(test: AssessmentDetail) {
  const [answers, setAnswers] = useState<Record<string, string>>(() =>
    Object.fromEntries(test.questions.map((q) => [q.item_id, q.answer ?? ''])),
  )
  const [state, setState] = useState<'saved' | 'saving' | Error>('saved')
  const unsaved = useRef(new Map<string, string>())
  const timer = useRef(0)
  const running = useRef<Promise<void> | null>(null)
  // The time since the last save belongs to the question that is being answered now.
  const spent = useRef<Record<string, number>>({})
  const since = useRef(0)
  useEffect(() => {
    since.current = performance.now()
  }, [])

  const flush = useCallback(async () => {
    window.clearTimeout(timer.current)
    while (running.current) await running.current
    if (!unsaved.current.size) return
    const work = async () => {
      setState('saving')
      while (unsaved.current.size) {
        const [id, text] = unsaved.current.entries().next().value!
        try {
          await saveAnswer(test.id, id, text, spent.current[id] ?? 0)
        } catch (error) {
          setState(error as Error)
          // Lost connections are tried again. A refusal will not change.
          if (error instanceof ApiError && error.status >= 400 && error.status < 500) unsaved.current.clear()
          else timer.current = window.setTimeout(() => void flush().catch(() => {}), 5 * WAIT)
          throw error
        }
        if (unsaved.current.get(id) === text) unsaved.current.delete(id)
      }
      setState('saved')
    }
    running.current = work().finally(() => {
      running.current = null
    })
    await running.current
  }, [test.id])

  const change = (id: string, text: string) => {
    const now = performance.now()
    spent.current[id] = (spent.current[id] ?? 0) + now - since.current
    since.current = now
    setAnswers((old) => ({ ...old, [id]: text }))
    unsaved.current.set(id, text)
    setState('saving')
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => void flush().catch(() => {}), WAIT)
  }

  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => {
      if (unsaved.current.size) event.preventDefault()
    }
    window.addEventListener('beforeunload', warn)
    return () => {
      window.removeEventListener('beforeunload', warn)
      void flush().catch(() => {})
    }
  }, [flush])

  return { answers, change, flush, state }
}

function useSecondsLeft(start: number | null | undefined, onEnd: () => void) {
  // Counted from what the server says, because the clock of this computer can be wrong.
  const [left, setLeft] = useState(start ?? null)
  const end = useRef(onEnd)
  useEffect(() => {
    end.current = onEnd
  })
  useEffect(() => {
    if (start == null) return
    const deadline = performance.now() + start * 1000
    const tick = window.setInterval(() => {
      const now = (deadline - performance.now()) / 1000
      setLeft(Math.max(0, now))
      if (now <= 0) {
        window.clearInterval(tick)
        end.current()
      }
    }, 500)
    return () => window.clearInterval(tick)
  }, [start])
  return left
}

const total = (questions: Question[]) => questions.reduce((n, q) => n + q.max_marks, 0)

/** "Section B: Short answer", as on a printed paper. */
function SectionTitle({ test, type }: { test: AssessmentDetail; type: QuestionType }) {
  const at = [...new Set(test.questions.map((q) => q.type))].indexOf(type)
  return (
    <h2 className="mt-8 mb-3 text-2xl font-bold">
      Section {String.fromCharCode(65 + at)}: {typeNames[type]}{' '}
      <span className="ml-2 font-sans text-base font-normal text-muted">
        {plural(total(test.questions.filter((q) => q.type === type)), 'mark')}
      </span>
    </h2>
  )
}

/** All questions on one page. Marks come after the end. */
export function Exam({ test }: { test: AssessmentDetail }) {
  const { answers, change, flush, state } = useAutosave(test)
  // Handing in goes on even if the last save was refused because the time is over.
  const submit = useSubmit(test.id, () => flush().catch(() => {}))
  const left = useSecondsLeft(test.seconds_left, () => submit.mutate())
  const [asking, setAsking] = useState(false)
  const open = test.questions.filter((q) => !answers[q.item_id]?.trim()).length
  const over = left === 0

  return (
    <div className="max-w-3xl">
      <div className="sticky top-0 z-1 -mx-4 flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-b border-line bg-page px-4 py-3">
        {left !== null && (
          <p role="timer" className={cn('font-display text-2xl font-extrabold tabular-nums', left < 60 && 'text-danger')}>
            {clock(left)}
          </p>
        )}
        <p role="status" className={cn('text-sm text-muted', state instanceof Error && 'text-danger')}>
          {state === 'saved' ? 'All answers saved' : state === 'saving' ? 'Saving…' : `Not saved. ${state.message}`}
        </p>
        <Button busy={submit.isPending} onClick={() => setAsking(true)}>
          Hand in
        </Button>
        {/* Read out once each, not every second. */}
        <p className="sr-only" aria-live="assertive">
          {left !== null && left <= 60 ? 'One minute left' : left !== null && left <= 300 ? 'Five minutes left' : ''}
        </p>
      </div>
      {over && <p className="mt-4 font-semibold">The time is over. Your answers are being handed in.</p>}
      <div className="mt-4">
        <FormError error={submit.error} />
      </div>
      {test.paper && (
        <p className="mt-4 font-semibold">
          Total: {plural(total(test.questions), 'mark')}. Answer all questions.
        </p>
      )}
      <ol className="mt-4 space-y-6">
        {test.questions.map((q, i) => (
          <li key={q.item_id}>
            {test.paper && q.type !== test.questions[i - 1]?.type && <SectionTitle test={test} type={q.type} />}
            <div className="rounded-2xl border border-line bg-surface p-6">
            <QuestionField
              question={q}
              value={answers[q.item_id] ?? ''}
              onChange={(text) => change(q.item_id, text)}
              onLeave={() => void flush().catch(() => {})}
              disabled={over || submit.isPending}
            />
            </div>
          </li>
        ))}
      </ol>
      <Button className="mt-6" busy={submit.isPending} onClick={() => setAsking(true)}>
        Hand in
      </Button>
      <ConfirmDialog
        open={asking && !over}
        onClose={() => setAsking(false)}
        title="Hand in now?"
        description={
          open
            ? `${plural(open, 'question has', 'questions have')} no answer. You cannot change anything after this.`
            : 'You cannot change anything after this.'
        }
        action="Hand in"
        busy={submit.isPending}
        error={submit.error}
        onConfirm={() => submit.mutate()}
      />
    </div>
  )
}
