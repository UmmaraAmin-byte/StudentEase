import { expect, test } from 'vitest'

import type { TopicMastery } from '../../lib/api'
import { weekChanges } from './week'

const now = Date.parse('2027-01-20T12:00:00Z')
const at = (daysAgo: number, probability: number) => ({
  predicted_at: new Date(now - daysAgo * 86_400_000).toISOString(),
  probability,
})
const topic = (name: string, history: ReturnType<typeof at>[], enough = true) =>
  ({ topic_id: name, name, enough, now: history.at(-1), history }) as TopicMastery

test('the week compares with the last estimate before it', () => {
  const { up, down } = weekChanges(
    [
      topic('up', [at(20, 0.2), at(8, 0.4), at(1, 0.6)]),
      topic('more', [at(3, 0.3), at(0, 0.8)]),
      topic('down', [at(9, 0.7), at(2, 0.5)]),
      topic('same', [at(9, 0.5), at(2, 0.52)]),
      topic('old', [at(30, 0.1), at(10, 0.9)]),
      topic('few', [at(9, 0.1), at(1, 0.9)], false),
    ],
    now,
  )
  expect(up.map((t) => [t.name, t.change])).toEqual([
    ['more', 50],
    ['up', 20],
  ])
  expect(down.map((t) => [t.name, t.change])).toEqual([['down', -20]])
})
