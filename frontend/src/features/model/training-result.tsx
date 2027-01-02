import type { TrainingRun } from '../../lib/api'
import { ErrorCurve } from './error-curve'
import { inputNames, percent } from './words'

/** What one training changed, measured on students who were left out of it. */
export function TrainingResult({ run }: { run: TrainingRun }) {
  const r = run.result
  if (!r) return null
  const inputs = Object.entries(r.inputs)
    .sort(([, a], [, b]) => b - a)
    .slice(0, 4)
  return (
    <>
      <table className="mt-4 w-full max-w-2xl text-left tabular-nums">
        <caption className="sr-only">Before and after the training, for students it has not seen</caption>
        <thead className="text-sm text-muted">
          <tr>
            <th className="py-1 pr-3 font-semibold">For students it has not seen</th>
            <th className="py-1 pr-3 text-right font-semibold">Before</th>
            <th className="py-1 text-right font-semibold">After</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line border-t border-line">
          <tr>
            <th scope="row" className="py-2 pr-3 font-normal">
              Error, lower is better
            </th>
            <td className="py-2 pr-3 text-right">{r.before.brier.toFixed(4)}</td>
            <td className="py-2 text-right font-semibold">{r.after.brier.toFixed(4)}</td>
          </tr>
          <tr>
            <th scope="row" className="py-2 pr-3 font-normal">
              Tells a right answer from a wrong one
            </th>
            <td className="py-2 pr-3 text-right">{percent(r.before.roc_auc)}</td>
            <td className="py-2 text-right font-semibold">{percent(r.after.roc_auc)}</td>
          </tr>
          <tr>
            <th scope="row" className="py-2 pr-3 font-normal">
              Expected right answers, when {percent(r.before.happened)} were right
            </th>
            <td className="py-2 pr-3 text-right">{percent(r.before.expected)}</td>
            <td className="py-2 text-right font-semibold">{percent(r.after.expected)}</td>
          </tr>
        </tbody>
      </table>
      <ErrorCurve points={r.curve} chosen={r.rounds} />
      {inputs.length > 0 && (
        <p className="mt-3 max-w-prose text-muted">
          It learned most from {inputs.map(([name]) => inputNames[name] ?? name).join(', ')}.
        </p>
      )}
    </>
  )
}
