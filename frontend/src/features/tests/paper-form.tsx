import type { FormEvent } from 'react'
import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'

import { Button } from '../../components/ui/button'
import { SelectField } from '../../components/ui/field'
import { FormError, LoadError, Loading } from '../../components/ui/states'
import type { Category, Paper, PaperPlan, Topic } from '../../lib/api'
import { formText } from '../../lib/form'
import { useMarks } from '../marks/queries'
import { Choices } from './choices'
import { paperNames, plural, typeNames } from './names'
import { useCreateTest, usePapers } from './queries'

const documents: Partial<Record<Category, [string, string]>> = {
  past_paper: ['past paper', 'past papers'],
  assignment: ['assignment', 'assignments'],
  lab_manual: ['lab manual', 'lab manuals'],
}

/** "10 multiple choice, 5 short answer" */
const contents = (plan: PaperPlan) =>
  Object.entries(plan.counts)
    .map(([type, n]) => `${n} ${typeNames[type as keyof typeof typeNames].toLowerCase()}`)
    .join(', ')

/** A practice test in the form of what the course is really graded by. */
export function PaperForm({ courseId, topics }: { courseId: string; topics: Topic[] }) {
  const [search] = useSearchParams()
  const navigate = useNavigate()
  const create = useCreateTest(courseId, (id) => navigate(`/courses/${courseId}/tests/${id}`))
  const papers = usePapers(courseId)
  const marks = useMarks(courseId)
  const [picked, setPicked] = useState<Paper | null>(null)
  const [missing, setMissing] = useState(false)

  const error = papers.error ?? marks.error
  if (error)
    return <LoadError error={error} onRetry={() => [papers, marks].forEach((q) => q.error && q.refetch())} />
  if (!papers.data || !marks.data) return <Loading label="Loading…" />

  const parts = marks.data.parts
  const asked = papers.data.find((p) => p.paper === search.get('paper'))?.paper
  const offered = papers.data.filter((p) => p.paper === asked || parts.some((part) => part.kind === p.paper))
  const list = offered.length ? offered : papers.data
  const plan = list.find((p) => p.paper === (picked ?? asked)) ?? list[0]
  const weight = (paper: Paper) => {
    const part = parts.find((p) => p.kind === paper)
    if (!part) return null
    const share = paper.startsWith('lab_') ? marks.data!.lab_share : 100 - marks.data!.lab_share
    const each = (part.weight * share) / 100 / part.marks.length
    return `${Math.round(each * 10) / 10}% of your grade${part.marks.length > 1 ? ' each' : ''}`
  }
  const [one, many] = documents[plan.like] ?? ['document', 'documents']
  // A midterm asks about the first half of the course. Everything else can be about all of it.
  const start = plan.paper.endsWith('midterm') ? topics.slice(0, Math.ceil(topics.length / 2)) : topics

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const chosen = form.getAll('topics') as string[]
    setMissing(!chosen.length)
    if (!chosen.length) return
    create.mutate({
      mode: 'mock',
      paper: plan.paper,
      topic_ids: chosen.length === topics.length ? [] : chosen,
      types: ['mcq'], // the paper decides
      question_count: 10,
      minutes: Number(formText(form, 'minutes')) || null,
    })
  }

  return (
    <form onSubmit={submit} className="space-y-6">
      <FormError error={missing ? new Error('Choose at least one topic.') : create.error} />
      <fieldset>
        <legend className="mb-2 font-semibold">I am preparing for</legend>
        <div className="grid gap-2 sm:grid-cols-2">
          {list.map((p) => (
            <label
              key={p.paper}
              className="flex min-h-11 items-start gap-3 rounded-lg border border-line px-3 py-2.5 has-checked:border-brand has-checked:bg-brand/5"
            >
              <input
                type="radio"
                name="paper"
                checked={p === plan}
                onChange={() => setPicked(p.paper)}
                className="mt-0.5 size-5 shrink-0 accent-brand"
              />
              <span>
                <span className="block font-semibold">{paperNames[p.paper]}</span>
                <span className="text-sm text-muted">{weight(p.paper)}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      <div className="rounded-lg bg-page px-4 py-3">
        <p>
          <strong>{plan.minutes ? plural(plan.minutes, 'minute') : 'No clock'}:</strong> {contents(plan)}
        </p>
        <p className="mt-1 text-sm text-muted">
          {plan.examples
            ? `The questions follow the style of your ${plural(plan.examples, one, many)}.`
            : `Upload ${many}, and the questions follow your teacher’s style.`}
          {!plan.examples && (
            <>
              {' '}
              <Link to={`/courses/${courseId}`} className="font-semibold text-brand underline">
                Upload
              </Link>
            </>
          )}
        </p>
      </div>
      {plan.minutes && plan.shortest !== plan.minutes && (
        <SelectField label="Length" name="minutes" key={plan.paper}>
          <option value={plan.minutes}>Full, {plan.minutes} minutes</option>
          <option value={plan.shortest!}>Half, {plan.shortest} minutes</option>
        </SelectField>
      )}
      <Choices
        key={`${plan.paper}-topics`}
        legend="Topics"
        name="topics"
        options={topics.map((t) => [t.id, t.name])}
        start={start.map((t) => t.id)}
      />
      <Button type="submit" busy={create.isPending}>
        Prepare {paperNames[plan.paper].toLowerCase()}
      </Button>
    </form>
  )
}
