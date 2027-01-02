import type { ModelPageData } from '../../lib/api'

type Score = NonNullable<ModelPageData['test']>['before']

export const percent = (share: number) => `${(100 * share).toFixed(1)}%`

/** How far the expected share of right answers is from the real one. */
export function tooHopeful({ expected, happened }: Pick<Score, 'expected' | 'happened'>): string {
  const points = 100 * (expected - happened)
  const size = Math.abs(points).toFixed(1)
  if (size === '0.0') return 'exactly right'
  return `${size} points too ${points > 0 ? 'high' : 'low'}`
}

export const inputNames: Record<string, string> = {
  attempts: 'how often a topic was practised',
  correct: 'right answers on the topic',
  incorrect: 'wrong answers on the topic',
  success_rate: 'the success rate on the topic',
  recent_rate: 'the last five answers on the topic',
  overall_answers: 'how many questions were answered in all',
  overall_rate: 'the success rate on all topics',
  slowness: 'how slow the answers were',
  level: 'the level of the question',
  gap_days: 'the days since the last practice',
  is_new_topic: 'whether the topic was new',
}
