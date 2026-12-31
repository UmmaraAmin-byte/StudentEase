import { describe, expect, it } from 'vitest'

import { countdown, daysUntil, fromLocalInput, toLocalInput } from './dates'

describe('dates', () => {
  it('counts calendar days, not 24-hour blocks', () => {
    const lateEvening = new Date(2027, 0, 10, 23, 30)
    expect(daysUntil(new Date(2027, 0, 11, 8, 0).toISOString(), lateEvening)).toBe(1)
    expect(daysUntil(new Date(2027, 0, 10, 23, 59).toISOString(), lateEvening)).toBe(0)
    expect(daysUntil(new Date(2027, 0, 9, 8, 0).toISOString(), lateEvening)).toBe(-1)
  })

  it('describes the countdown', () => {
    expect([-1, 0, 1, 4].map(countdown)).toEqual([
      'Exam finished',
      'Exam today',
      '1 day left',
      '4 days left',
    ])
  })

  it('keeps the same moment through a form field', () => {
    const iso = '2027-01-20T04:30:00.000Z'
    expect(fromLocalInput(toLocalInput(iso))).toBe(iso)
    expect(fromLocalInput('')).toBeNull()
  })
})
