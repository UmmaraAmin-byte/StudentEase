import { Link } from 'react-router'

import { LoadError } from '../../components/ui/states'
import { useCardsWaiting } from '../review/queries'
import { plural } from '../tests/names'

export function CardsDue() {
  const cards = useCardsWaiting()
  if (cards.error) return <LoadError error={cards.error} onRetry={() => cards.refetch()} />
  if (!cards.data?.length) return null
  return (
    <section aria-labelledby="cards" className="mt-10">
      <h2 id="cards" className="text-2xl font-bold">
        Cards to review today
      </h2>
      <p className="text-muted">Your wrong answers and key sentences. A round takes about 5 minutes.</p>
      <ul className="mt-3 divide-y divide-line rounded-2xl border border-line bg-surface">
        {cards.data.map((c) => (
          <li key={c.course_id}>
            <Link
              to={`/courses/${c.course_id}/review`}
              className="flex min-h-14 flex-wrap items-center gap-x-4 px-4 py-2 hover:bg-page"
            >
              <span className="flex-1 font-semibold wrap-anywhere">{c.course}</span>
              <span className="font-semibold text-brand">Review {plural(c.waiting, 'card')}</span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  )
}
