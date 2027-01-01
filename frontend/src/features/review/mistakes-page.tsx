import { useState } from 'react'
import { Link, useParams } from 'react-router'

import { Passage } from '../../components/passage'
import { buttonClass } from '../../components/ui/button'
import { SelectField } from '../../components/ui/field'
import { Empty, LoadError, Loading } from '../../components/ui/states'
import type { Card } from '../../lib/api'
import { useCourse } from '../courses/queries'
import { plural } from '../tests/names'
import { useMistakes } from './queries'

/** Every wrong answer of a course, with the right one and where it stands in the notes. */
export function MistakesPage() {
  const { courseId = '' } = useParams()
  const course = useCourse(courseId)
  const mistakes = useMistakes(courseId)
  const [topic, setTopic] = useState('')
  const error = course.error ?? mistakes.error
  if (error) return <LoadError error={error} onRetry={() => (course.error ? course : mistakes).refetch()} />
  if (!course.data || !mistakes.data) return <Loading label="Loading your mistakes…" />
  const names = new Map(mistakes.data.map((m) => [m.topic_id, m.topic]))
  const count = (id: string) => mistakes.data.filter((m) => m.topic_id === id).length
  const topics = [...names].sort((a, b) => count(b[0]) - count(a[0]))
  const shown = mistakes.data.filter((m) => !topic || m.topic_id === topic)
  const learned = mistakes.data.filter((m) => m.learned).length

  return (
    <div className="max-w-3xl">
      <Link to={`/courses/${courseId}`} className="font-semibold text-brand underline wrap-anywhere">
        Back to {course.data.title}
      </Link>
      <h1 className="mt-3 text-4xl font-extrabold tracking-tight">Your mistakes</h1>
      {mistakes.data.length === 0 ? (
        <div className="mt-8">
          <Empty title="No mistakes yet">
            <p className="mb-5">Questions you get wrong in a test are collected here, so you can learn from them.</p>
            <Link to={`/courses/${courseId}/tests`} className={buttonClass()}>
              Go to practice tests
            </Link>
          </Empty>
        </div>
      ) : (
        <>
          <p className="mt-2 text-muted">
            {plural(mistakes.data.length, 'wrong answer')}, newest first. {learned} learned since.
          </p>
          <div className="my-6 flex flex-wrap items-end gap-4">
            <Link to={`/courses/${courseId}/review`} className={buttonClass()}>
              Practise them again
            </Link>
            {topics.length > 1 && (
              <SelectField label="Topic" value={topic} onChange={(e) => setTopic(e.target.value)}>
                <option value="">All topics</option>
                {topics.map(([id, name]) => (
                  <option key={id} value={id}>
                    {name} ({count(id)})
                  </option>
                ))}
              </SelectField>
            )}
          </div>
          <ul className="space-y-4">
            {shown.map((m) => (
              <Mistake key={m.question_id} courseId={courseId} card={m} />
            ))}
          </ul>
        </>
      )}
    </div>
  )
}

const words = (text: string) => ({ true: 'True', false: 'False' })[text] ?? text

function Mistake({ courseId, card }: { courseId: string; card: Card }) {
  return (
    <li className="rounded-2xl border border-line bg-surface p-5">
      <p className="text-sm text-muted wrap-anywhere">
        {card.topic}
        {card.learned && ' · Learned'}
      </p>
      <h2 className="mt-1 text-lg font-bold whitespace-pre-wrap wrap-anywhere">{card.front}</h2>
      <p className="mt-3 whitespace-pre-wrap wrap-anywhere">
        <span className="font-semibold">You answered: </span>
        {card.given ? words(card.given) : 'nothing'}
      </p>
      <p className="mt-1 whitespace-pre-line wrap-anywhere">
        <span className="font-semibold">Right answer: </span>
        {words(card.answer)}
      </p>
      <details className="mt-2">
        <summary className="min-h-11 cursor-pointer py-2 font-semibold text-brand">Why</summary>
        {card.misconception && (
          <p className="mb-2 wrap-anywhere">
            <span className="font-semibold">The mistake behind it: </span>
            {card.misconception}
          </p>
        )}
        <p className="whitespace-pre-wrap wrap-anywhere">{card.explanation}</p>
        {card.source?.quote && <Passage courseId={courseId} passage={card.source} />}
      </details>
    </li>
  )
}
