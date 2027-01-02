import type { Assessment } from '../../lib/api'
import { average, type Guess, paperOf, type Piece } from './grades'

export type Estimate = { percent: number; source: string }

const NOTHING_KNOWN = 60

/** What open work will probably bring. The best evidence that exists is used, and named. */
export function estimator(all: Piece[], tests: Assessment[], readiness: number | null, exam: number | null = null): (piece: Piece) => Estimate {
  return (piece) => {
    const paper = paperOf(piece.kind)
    // The newest test comes first.
    const practice = tests.find((t) => paper && t.paper === paper && t.stage === 'finished' && t.max_marks)
    if (practice)
      return { percent: (100 * (practice.marks ?? 0)) / practice.max_marks!, source: 'from your last practice of it' }
    if (exam != null && piece.kind === 'final') return { percent: exam, source: 'predicted from your marks by the exam model' }
    if (readiness != null && (piece.kind === 'final' || piece.kind === 'midterm'))
      return { percent: readiness, source: 'from your readiness score' }
    const same = average(all.filter((p) => p.part === piece.part))
    if (same != null) return { percent: same, source: 'your average in this part' }
    const half = average(all.filter((p) => p.lab === piece.lab))
    if (half != null) return { percent: half, source: `your average in the ${piece.lab ? 'lab' : 'theory'}` }
    const rest = average(all)
    if (rest != null) return { percent: rest, source: 'your average so far' }
    return { percent: NOTHING_KNOWN, source: 'a guess, because there are no marks yet' }
  }
}

export const guessOf =
  (estimate: (piece: Piece) => Estimate, tried: Record<number, number> = {}): Guess =>
  (piece) =>
    tried[piece.part] ?? estimate(piece).percent

export type Gain = { topic_id: string; name: string; marks: number | null }

const WELL_KNOWN = 0.9

/** How many marks of the course each topic can still add in the final, the most first. Topics
 * without enough answers are unknown and come last. */
export function gains(
  parts: { topic_id: string; name: string; share: number; probability: number | null }[],
  finalPoints: number,
): Gain[] {
  return parts
    .map((p) => ({
      topic_id: p.topic_id,
      name: p.name,
      marks: p.probability == null ? null : Math.max(0, WELL_KNOWN - p.probability) * p.share * finalPoints,
    }))
    .filter((g) => g.marks == null || g.marks >= 0.1)
    .sort((a, b) => (b.marks ?? -1) - (a.marks ?? -1))
}
