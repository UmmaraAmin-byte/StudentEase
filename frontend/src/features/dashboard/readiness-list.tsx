import { Link } from 'react-router'

import { LoadError } from '../../components/ui/states'
import { useAllReadiness } from '../progress/queries'
import { RangeBar } from '../progress/range-bar'

export function ReadinessList() {
  const all = useAllReadiness()
  if (all.error)
    return (
      <div className="mt-10">
        <LoadError error={all.error} onRetry={() => all.refetch()} />
      </div>
    )
  if (!all.data?.length) return null
  return (
    <section aria-labelledby="ready" className="mt-10">
      <h2 id="ready" className="text-2xl font-bold">
        How ready you are
      </h2>
      <p className="text-muted">Out of 100, with the likely range. The dark line is your target.</p>
      <ul className="mt-3 divide-y divide-line rounded-2xl border border-line bg-surface">
        {all.data.map((c) => {
          const [low, high] = [Math.round(c.low), Math.round(c.high)]
          return (
            <li key={c.course_id}>
              <Link to={`/courses/${c.course_id}/progress`} className="block px-5 py-4 hover:bg-page">
                <span className="mb-2 flex flex-wrap items-baseline justify-between gap-x-4">
                  <span className="font-semibold wrap-anywhere">{c.course}</span>
                  {c.score == null ? (
                    <span className="text-muted">Not enough answers yet</span>
                  ) : (
                    <span>
                      <strong className="font-display text-2xl tabular-nums">{Math.round(c.score)}</strong>{' '}
                      <span className="text-muted tabular-nums">
                        ({low} to {high})
                      </span>
                    </span>
                  )}
                </span>
                {c.score != null && <RangeBar low={low} mid={c.score} high={high} target={c.target} />}
                {c.weakest && (
                  <span className="mt-2 block text-sm text-muted wrap-anywhere">
                    Weakest: {c.weakest}
                    {c.strongest && ` · Strongest: ${c.strongest}`}
                  </span>
                )}
              </Link>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
