import { expect, test } from 'vitest'

import { daysLeft, rupees } from './access'

test('a started day counts as a day left', () => {
  const now = Date.parse('2027-01-01T12:00:00Z')
  expect(daysLeft('2027-01-01T13:00:00Z', now)).toBe(1)
  expect(daysLeft('2027-01-08T12:00:00Z', now)).toBe(7)
  expect(daysLeft('2026-12-01T12:00:00Z', now)).toBe(0)
})

test('prices are easy to read', () => expect(rupees(1500)).toBe('Rs 1,500'))
