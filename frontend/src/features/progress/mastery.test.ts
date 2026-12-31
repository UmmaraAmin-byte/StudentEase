import { expect, test } from 'vitest'

import { trend } from './mastery-list'

const at = (probability: number) => ({
  probability,
  low: 0,
  high: 1,
  answers_used: 1,
  predicted_at: '2026-12-01T10:00:00Z',
})

test('a trend is named only when it is real', () => {
  expect(trend([at(0.5)])).toBeNull()
  expect(trend([at(0.5), at(0.53)])).toMatch(/^About the same since 1 Dec|^About the same since Dec 1/)
  expect(trend([at(0.5), at(0.4), at(0.62)])).toMatch(/^Up 12 points/)
  expect(trend([at(0.62), at(0.5)])).toMatch(/^Down 12 points/)
})
