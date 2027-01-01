import type { TopicMastery } from '../../lib/api'
import { weekChanges } from './week'

type Moves = { id: string; name: string; change: number }[]

/** What moved lately, in words. Shown only if something did. */
export function LastWeek({ topics }: { topics: TopicMastery[] }) {
  const { up, down } = weekChanges(topics)
  if (!up.length && !down.length) return null
  return (
    <section aria-labelledby="week" className="mb-10 max-w-3xl rounded-2xl border border-line bg-surface p-5">
      <h2 id="week" className="text-2xl font-bold">
        In the last 7 days
      </h2>
      <div className="mt-3 grid gap-5 sm:grid-cols-2">
        <Changed title={`${up.length} ${up.length === 1 ? 'topic' : 'topics'} got better`} moves={up} />
        <Changed title={`${down.length} ${down.length === 1 ? 'topic' : 'topics'} got weaker`} moves={down} />
      </div>
    </section>
  )
}

function Changed({ title, moves }: { title: string; moves: Moves }) {
  if (!moves.length) return null
  return (
    <div>
      <h3 className="font-sans font-semibold">{title}</h3>
      <ul className="mt-1">
        {moves.slice(0, 3).map((m) => (
          <li key={m.id} className="wrap-anywhere">
            {m.name}: {m.change > 0 ? 'up' : 'down'} {Math.abs(m.change)} points
          </li>
        ))}
      </ul>
    </div>
  )
}
