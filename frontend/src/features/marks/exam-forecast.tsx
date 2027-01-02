import { Link } from 'react-router'

import type { ExamPrediction } from '../../lib/api'
import { RangeBar } from '../progress/range-bar'

/** What the trained model expects in the final exam of the theory. */
export function ExamForecast({ exam }: { exam: ExamPrediction }) {
  const [mark, low, high] = [exam.mark, exam.low, exam.high].map(Math.round)
  return (
    <section aria-labelledby="forecast" className="mt-6 rounded-2xl border border-line bg-surface p-5 sm:p-6">
      <h2 id="forecast" className="text-2xl font-bold">
        Your final exam, predicted
      </h2>
      <p className="mt-3 text-lg">
        <span className="font-display text-5xl font-extrabold tabular-nums">{mark}%</span> is likely, and four out of
        five students with marks like yours get {low} to {high}%.
      </p>
      <div className="mt-4 max-w-xl">
        <RangeBar low={low} mid={mark} high={high} />
      </div>
      <p className="mt-4 max-w-prose text-sm text-muted">
        Predicted from your saved marks by a model that we trained on real exam marks of university students. In a test
        it was {Math.round(exam.mean_error)} points off on average. It knows no midterms and no other university, so
        use it as a guide.{' '}
        <Link to="/model#exam" className="font-semibold text-brand underline">
          More about it
        </Link>
      </p>
    </section>
  )
}
