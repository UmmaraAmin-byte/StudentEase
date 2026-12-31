import { expect, test } from 'vitest'

import { clock, percent } from './names'

test('clock', () => {
  expect([3909, 299, 59.2, 0, -3].map(clock)).toEqual(['1:05:09', '4:59', '1:00', '0:00', '0:00'])
})

test('percent of an empty test is zero', () => {
  expect([percent(1, 3), percent(0, 0)]).toEqual([33, 0])
})
