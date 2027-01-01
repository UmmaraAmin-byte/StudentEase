import type { FormEvent } from 'react'
import { useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'

import { NeedsAi } from '../../components/ai-notice'
import { Button } from '../../components/ui/button'
import { SelectField, TextField } from '../../components/ui/field'
import { fieldErrors, FormError, LoadError, Loading } from '../../components/ui/states'
import type { Assessment, NewAssessment, QuestionType, Topic } from '../../lib/api'
import { formText } from '../../lib/form'
import { useCourse } from '../courses/queries'
import { useTopicMap } from '../topics/queries'
import { levelNames, modeNames, percent, typeNames } from './names'
import { useCreateTest, useTests } from './queries'

const stageNames: Record<Assessment['stage'], string> = {
  preparing: 'Being prepared',
  ready: 'Ready to start',
  in_progress: 'In progress',
  marking: 'Being marked',
  finished: 'Finished',
  failed: 'Could not be made',
}

export function TestsPage() {
  const { courseId = '' } = useParams()
  const course = useCourse(courseId)
  const map = useTopicMap(courseId)
  const tests = useTests(courseId)

  const error = course.error ?? map.error ?? tests.error
  if (error)
    return (
      <LoadError error={error} onRetry={() => [course, map, tests].forEach((q) => q.error && q.refetch())} />
    )
  if (!course.data || !map.data || !tests.data) return <Loading label="Loading tests…" />
  const topics = map.data.topics.filter((t) => t.sources.length > 0)

  return (
    <>
      <Link to={`/courses/${courseId}`} className="font-semibold text-brand underline wrap-anywhere">
        Back to {course.data.title}
      </Link>
      <h1 className="mt-3 text-4xl font-extrabold tracking-tight">Practice tests</h1>
      <NeedsAi what="making new tests">
        {topics.length ? (
          <NewTest courseId={courseId} topics={topics} />
        ) : (
          <p className="my-6">
            Questions are made from the topics of your course.{' '}
            <Link to={`/courses/${courseId}/topics`} className="font-semibold text-brand underline">
              Build the topic map first
            </Link>
          </p>
        )}
      </NeedsAi>

      {tests.data.length > 0 && (
        <section className="mt-10">
          <h2 className="mb-3 text-2xl font-bold">Your tests</h2>
          <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
            {tests.data.map((t) => (
              <li key={t.id}>
                <Link
                  to={`/courses/${courseId}/tests/${t.id}`}
                  className="flex min-h-14 flex-wrap items-center gap-x-4 px-4 py-2 hover:bg-page"
                >
                  <span className="flex-1 font-semibold">{modeNames[t.mode]}</span>
                  <span className="text-sm text-muted">
                    {new Date(t.created_at).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}
                  </span>
                  <span className="min-w-28 text-right text-sm font-semibold">
                    {t.stage === 'finished' && t.max_marks
                      ? `${percent(t.marks ?? 0, t.max_marks)}%`
                      : stageNames[t.stage]}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  )
}

const modes = [
  ['quiz', 'One question at a time, with feedback at once. It gets harder or easier as you answer.'],
  ['mock', 'Against the clock. Marks and feedback come at the end.'],
  ['diagnostic', 'A short check of every topic, to see where you stand.'],
] as const

const keyed: QuestionType[] = ['mcq', 'true_false', 'blank']

function NewTest({ courseId, topics }: { courseId: string; topics: Topic[] }) {
  const [search] = useSearchParams()
  const navigate = useNavigate()
  const create = useCreateTest(courseId, (id) => navigate(`/courses/${courseId}/tests/${id}`))
  const [mode, setMode] = useState<NewAssessment['mode']>(
    () => modes.find(([m]) => m === search.get('mode'))?.[0] ?? 'quiz',
  )
  const [missing, setMissing] = useState(false)
  const errors = fieldErrors(create.error)
  const only = topics.some((t) => t.id === search.get('topic')) ? search.get('topic') : null
  const types = (Object.keys(typeNames) as QuestionType[]).filter((t) => mode === 'mock' || keyed.includes(t))

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const chosen = form.getAll('types') as QuestionType[]
    const topicIds = form.getAll('topics') as string[]
    const nothing = mode !== 'diagnostic' && (!chosen.length || !topicIds.length)
    setMissing(nothing)
    if (nothing) return
    create.mutate({
      mode,
      types: mode === 'diagnostic' ? ['mcq'] : chosen,
      topic_ids: topicIds.length === topics.length || mode === 'diagnostic' ? [] : topicIds,
      level: (formText(form, 'level') || null) as NewAssessment['level'],
      question_count: Number(formText(form, 'question_count') || 10),
      minutes: mode === 'mock' ? Number(formText(form, 'minutes')) : null,
    })
  }

  return (
    <form onSubmit={submit} className="mt-6 max-w-2xl space-y-6 rounded-2xl border border-line bg-surface p-6">
      <h2 className="text-2xl font-bold">New test</h2>
      <FormError
        error={missing ? new Error('Choose at least one question type and one topic.') : create.error}
      />
      <fieldset>
        <legend className="sr-only">Kind of test</legend>
        {modes.map(([value, text]) => (
          <label key={value} className="flex items-start gap-3 py-2">
            <input
              type="radio"
              name="mode"
              className="mt-1 size-5 shrink-0 accent-brand"
              checked={mode === value}
              onChange={() => setMode(value)}
            />
            <span>
              <span className="block font-semibold">{modeNames[value]}</span>
              <span className="text-muted">{text}</span>
            </span>
          </label>
        ))}
      </fieldset>
      {mode !== 'diagnostic' && (
        <>
          <div className="grid gap-5 sm:grid-cols-2">
            {mode === 'quiz' ? (
              <TextField label="Questions" name="question_count" type="number" min={3} max={20} defaultValue={10} required />
            ) : (
              <TextField
                label="Minutes"
                name="minutes"
                type="number"
                min={5}
                max={240}
                defaultValue={Number(search.get('minutes')) || 30}
                required
                error={errors.minutes}
              />
            )}
            <SelectField label="Level" name="level" key={mode}>
              <option value="">{mode === 'quiz' ? 'Follows my answers' : 'Mixed'}</option>
              {Object.entries(levelNames).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </SelectField>
          </div>
          <Choices legend="Question types" name="types" key={mode} options={types.map((t) => [t, typeNames[t]])} start={['mcq']} />
          <Choices
            legend="Topics"
            name="topics"
            options={topics.map((t) => [t.id, t.name])}
            start={only ? [only] : topics.map((t) => t.id)}
          />
        </>
      )}
      <Button type="submit" busy={create.isPending}>
        Prepare test
      </Button>
    </form>
  )
}

const MANY = 8

type ChoicesProps = { legend: string; name: string; options: [string, string][]; start: string[] }

function Choices({ legend, name, options, start }: ChoicesProps) {
  const box = useRef<HTMLFieldSetElement>(null)
  const setAll = (on: boolean) =>
    box.current?.querySelectorAll('input').forEach((input) => {
      input.checked = on
    })
  return (
    <fieldset ref={box}>
      <legend className="mb-1 font-semibold">{legend}</legend>
      {options.length > MANY && (
        <div className="-ml-4 flex flex-wrap">
          <Button variant="quiet" onClick={() => setAll(true)}>
            Choose all {options.length}
          </Button>
          <Button variant="quiet" onClick={() => setAll(false)}>
            Choose none
          </Button>
        </div>
      )}
      <div className="grid max-h-64 gap-x-6 overflow-y-auto sm:grid-cols-2">
        {options.map(([value, label]) => (
          <label key={value} className="flex min-h-11 items-center gap-3">
            <input
              type="checkbox"
              name={name}
              value={value}
              defaultChecked={start.includes(value)}
              className="size-5 shrink-0 accent-brand"
            />
            <span className="wrap-anywhere">{label}</span>
          </label>
        ))}
      </div>
    </fieldset>
  )
}
