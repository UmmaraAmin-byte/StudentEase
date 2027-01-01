import { Link } from 'react-router'

import { buttonClass } from '../../components/ui/button'
import type { Mastery, TopicMastery } from '../../lib/api'
import { formatShortDay } from '../../lib/dates'
import { plural } from '../tests/names'
import { RangeBar } from './range-bar'

const pct = (p: number) => Math.round(p * 100)

/** What changed since the first prediction, in words. Small moves are noise. */
export function trend(history: TopicMastery['history']): string | null {
  const first = history[0]
  const last = history.at(-1)
  if (!first || !last || history.length < 2) return null
  const change = pct(last.probability) - pct(first.probability)
  const since = formatShortDay(first.predicted_at)
  if (Math.abs(change) < 5) return `About the same since ${since}`
  return `${change > 0 ? 'Up' : 'Down'} ${Math.abs(change)} points since ${since}`
}

export function MasteryList({ courseId, mastery }: { courseId: string; mastery: Mastery }) {
  const known = mastery.topics.filter((t) => t.enough && t.now)
  const unknown = mastery.topics.filter((t) => !t.enough)
  // The ones that are nearly there come first.
  unknown.sort((a, b) => (b.now?.answers_used ?? 0) - (a.now?.answers_used ?? 0))
  known.sort((a, b) => a.now!.probability - b.now!.probability)
  return (
    <div className="space-y-10">
      {known.length > 0 && (
        <section>
          <h2 className="text-2xl font-bold">What you know, weakest first</h2>
          <p className="mt-1 mb-5 max-w-prose text-muted">
            The number is the estimated chance that you answer a medium question on the topic right
            today. The bar shows the likely range: about 4 of 5 students are inside it.
          </p>
          <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
            {known.map((t) => (
              <Known key={t.topic_id} courseId={courseId} topic={t} />
            ))}
          </ul>
        </section>
      )}
      {unknown.length > 0 && (
        <section>
          <h2 className="text-2xl font-bold">Not enough answers yet</h2>
          <p className="mt-1 mb-5 max-w-prose text-muted">
            An estimate needs {mastery.answers_needed} answers on a topic.
          </p>
          <Unknown courseId={courseId} topics={unknown.slice(0, SHOWN)} needed={mastery.answers_needed} />
          {unknown.length > SHOWN && (
            <details className="mt-3">
              <summary className="min-h-11 cursor-pointer py-2 font-semibold text-brand">
                Show {unknown.length - SHOWN} more
              </summary>
              <Unknown courseId={courseId} topics={unknown.slice(SHOWN)} needed={mastery.answers_needed} />
            </details>
          )}
        </section>
      )}
    </div>
  )
}

const SHOWN = 8

function Unknown({ courseId, topics, needed }: { courseId: string; topics: TopicMastery[]; needed: number }) {
  return (
    <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
      {topics.map((t) => (
        <li key={t.topic_id} className="flex flex-wrap items-center gap-x-4 px-4 py-2">
          <span className="min-w-40 flex-1 font-semibold wrap-anywhere">{t.name}</span>
          <span className="text-sm text-muted">
            {plural(t.now?.answers_used ?? 0, 'answer')} of {needed}
          </span>
          <Practise courseId={courseId} topic={t} />
        </li>
      ))}
    </ul>
  )
}

function Known({ courseId, topic }: { courseId: string; topic: TopicMastery }) {
  const now = topic.now!
  const [low, mid, high] = [pct(now.low), pct(now.probability), pct(now.high)]
  return (
    <li className="px-4 py-3">
      <div className="flex flex-wrap items-center gap-x-4">
        <span className="min-w-40 flex-1 font-semibold wrap-anywhere">{topic.name}</span>
        <span>
          <span className="font-display text-2xl font-extrabold tabular-nums">{mid}%</span>{' '}
          <span className="text-muted tabular-nums">
            ({low} to {high}%)
          </span>
        </span>
        <Practise courseId={courseId} topic={topic} />
      </div>
      <div className="mt-1">
        <RangeBar low={low} mid={mid} high={high} />
      </div>
      <p className="mt-2 text-sm text-muted">
        From {plural(now.answers_used, 'answer')}
        {trend(topic.history) && ` · ${trend(topic.history)}`}
      </p>
    </li>
  )
}

const Practise = ({ courseId, topic }: { courseId: string; topic: TopicMastery }) => (
  <Link
    to={`/courses/${courseId}/tests?topic=${topic.topic_id}`}
    aria-label={`Practise ${topic.name}`}
    className={buttonClass('quiet', 'print:hidden')}
  >
    Practise
  </Link>
)
