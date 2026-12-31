import type { Readiness } from '../../lib/api'
import { RangeBar } from './range-bar'
import { ReadinessChart } from './readiness-chart'

const pct = (n: number) => `${Math.round(100 * n)}%`

/** The score of one course, what it is made of, and how it moved. */
export function ReadinessReport({ readiness: r }: { readiness: Readiness }) {
  const scored = r.history.filter((p) => p.score != null)
  return (
    <section aria-labelledby="readiness" className="mb-10 rounded-2xl border border-line bg-surface p-5">
      <h2 id="readiness" className="text-2xl font-bold">
        Readiness
      </h2>
      {r.score == null ? (
        <p className="mt-2 max-w-prose">
          There is no number yet. Your answers cover {pct(r.coverage)} of the exam, and a fair estimate
          needs 60%. Practise these topics next: {r.missing.slice(0, 5).join(', ')}.
        </p>
      ) : (
        <>
          <p className="mt-2">
            <span className="font-display text-5xl font-extrabold tabular-nums">{Math.round(r.score)}</span>{' '}
            <span className="text-lg text-muted">
              of 100, likely between {Math.round(r.low)} and {Math.round(r.high)}
            </span>
          </p>
          <div className="mt-4 max-w-2xl">
            <RangeBar low={r.low} mid={r.score} high={r.high} target={r.target} />
          </div>
          <p className="mt-3 max-w-prose text-muted">
            {r.target != null && `The dark line is your target of ${Math.round(r.target)}. `}
            Your answers cover {pct(r.coverage)} of the exam
            {r.missing.length > 0 && `. Not counted yet: ${r.missing.join(', ')}`}. This is an estimate of
            what you know, and not a prediction of your grade.
          </p>
        </>
      )}
      {scored.length > 1 && <ReadinessChart points={scored} target={r.target} />}
      <details className="mt-5 print:hidden">
        <summary className="min-h-11 cursor-pointer font-semibold text-brand">How the score is made</summary>
        <p className="max-w-prose text-muted">
          Each topic gives points: its share of the exam times your estimated chance to answer right.
          Topics without enough answers are left out, and the rest is scaled to 100.
        </p>
        <div role="region" aria-label="Parts of the score" tabIndex={0} className="mt-3 overflow-x-auto">
          <table className="w-full max-w-2xl text-left tabular-nums">
            <thead className="text-sm text-muted">
              <tr>
                <th className="py-2 pr-4 font-semibold">Topic</th>
                <th className="py-2 pr-4 text-right font-semibold">Exam share</th>
                <th className="py-2 pr-4 text-right font-semibold">Estimate</th>
                <th className="py-2 text-right font-semibold">Points</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {r.parts.map((p) => (
                <tr key={p.topic_id}>
                  <td className="min-w-32 py-2 pr-4 wrap-anywhere">{p.name}</td>
                  <td className="py-2 pr-4 text-right">{pct(p.share)}</td>
                  <td className="py-2 pr-4 text-right">{p.probability == null ? 'Unknown' : pct(p.probability)}</td>
                  <td className="py-2 text-right">{p.points == null ? 'None' : p.points.toFixed(1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  )
}
