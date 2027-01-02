import { expect, test } from 'vitest'

import { percent, tooHopeful } from './words'

test('says in which direction the estimates were wrong', () => {
  expect(tooHopeful({ expected: 0.854, happened: 0.765 })).toBe('8.9 points too high')
  expect(tooHopeful({ expected: 0.7, happened: 0.72 })).toBe('2.0 points too low')
  expect(tooHopeful({ expected: 0.7001, happened: 0.7 })).toBe('exactly right')
  expect(percent(0.6494)).toBe('64.9%')
})
