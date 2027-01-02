import { describe, expect, test } from 'vitest'

import type { CourseMarks, GradedPart } from '../../lib/api'
import { atLeast, average, bandOf, gpa, needed, neededGpa, pieces, result, standing, type Scale } from './grades'

const comsats: Scale = {
  bands: (
    [
      ['A', 85, 4], ['A-', 80, 3.66], ['B+', 75, 3.33], ['B', 71, 3], ['B-', 68, 2.66], ['C+', 64, 2.33],
      ['C', 61, 2], ['C-', 58, 1.66], ['D+', 54, 1.3], ['D', 50, 1], ['F', 0, 0],
    ] as const
  ).map(([letter, lowest, points]) => ({ letter, lowest, points })),
  rounds: true,
  passes_apart: true,
}
const band = (letter: string) => comsats.bands.find((b) => b.letter === letter)!

const part = (kind: GradedPart['kind'], weight: number, outOf: number, ...got: (number | null)[]): GradedPart => ({
  kind, name: kind, weight, marks: got.map((g) => ({ got: g, out_of: outOf })),
})
const theory = (final: number | null) => [
  part('quiz', 15, 10, 8, 6, 7, 9), // 75% of 15
  part('assignment', 10, 20, 18, 16, 20, 18), // 90% of 10
  part('midterm', 25, 25, 20), // 80% of 25
  part('final', 50, 50, final),
]
const lab = (final: number | null) => [
  part('lab_assignment', 25, 10, 8, 8, 8, 8),
  part('lab_midterm', 25, 25, 20),
  part('lab_final', 50, 50, final),
]
const course = (parts: GradedPart[], lab_share = 0) => pieces({ parts, lab_share } as CourseMarks)
const zero = () => 0
const isFinal = (p: { kind: string }) => p.kind === 'final'

describe('a course without a lab', () => {
  const all = course(theory(null))

  test('splits 100 marks into earned, lost and open', () => {
    const { earned, lost, open } = standing(all)
    expect(earned).toBeCloseTo(11.25 + 9 + 20)
    expect(lost).toBeCloseTo(50 - 40.25)
    expect(open).toBeCloseTo(50)
    expect(average(all)).toBeCloseTo(80.5)
    expect(average(course([part('final', 100, 50, null)]))).toBeNull()
  })

  test('says what the final needs, with rounding', () => {
    // 79.5 rounds to 80, so 39.25 of the 50 marks are missing.
    const need = needed(all, isFinal, zero, band('A-'), comsats)
    expect(need.percent).toBeCloseTo(78.5)
    expect(need.state).toBe('possible')
    expect(result(course(theory(39.25)), zero, comsats).band.letter).toBe('A-')
    expect(result(course(theory(39.2)), zero, comsats).band.letter).toBe('B+')
    const exact = { ...comsats, rounds: false }
    expect(needed(all, isFinal, zero, band('A-'), exact).percent).toBeCloseTo(79.5)
  })

  test('knows what cannot be reached and what is already sure', () => {
    const poor = course([part('midterm', 50, 50, 10), part('final', 50, 50, null)])
    expect(needed(poor, isFinal, zero, band('A'), comsats).state).toBe('impossible')
    const good = course([part('midterm', 60, 60, 60), part('final', 40, 40, null)])
    expect(needed(good, isFinal, zero, band('D'), comsats).state).toBe('safe')
    expect(needed(poor, isFinal, zero, band('F'), comsats).state).toBe('safe')
    // Nothing is open any more, so nothing can change the grade.
    expect(needed(course(theory(0)), isFinal, zero, band('A'), comsats).state).toBe('impossible')
  })
})

describe('a course with a lab of 25%', () => {
  test('counts the lab as a quarter', () => {
    const all = course([...theory(40), ...lab(45)], 25)
    expect(all.reduce((n, p) => n + p.points, 0)).toBeCloseTo(100)
    expect(result(all, zero, comsats).total).toBeCloseTo(0.75 * 80.25 + 0.25 * 85)
  })

  test('fails with a failed lab, whatever the total is', () => {
    const all = course([...theory(50), ...lab(0)], 25)
    const r = result(all, zero, comsats)
    expect(r.total).toBeGreaterThan(75)
    expect(r).toMatchObject({ failed: 'lab', band: { letter: 'F' } })
    expect(result(all, zero, { ...comsats, passes_apart: false }).band.letter).toBe('B+')
  })

  test('asks at least for a pass in each half', () => {
    const all = course([...theory(50), ...lab(null)], 25)
    const need = needed(all, (p) => p.kind === 'lab_final', zero, band('D'), comsats)
    // 40 of 100 lab marks are earned. 49.5 are a pass, and the lab final counts 50.
    expect(need.percent).toBeCloseTo(19)
  })

  test('uses the guess for the other open work', () => {
    const all = course([...theory(null), ...lab(null)], 25)
    const sure = needed(all, isFinal, () => 90, band('B+'), comsats).percent
    const unsure = needed(all, isFinal, () => 60, band('B+'), comsats).percent
    expect(unsure - sure).toBeCloseTo((0.3 * 12.5 * 100) / 37.5)
  })
})

test('grades change exactly at their border', () => {
  expect([84.49, 84.5, 70.5, 70.4, 49.5, 49.4, 100].map((n) => bandOf(n, comsats).letter)).toEqual(
    ['A-', 'A', 'B', 'B-', 'D', 'F', 'A'],
  )
})

test('GPA weighs each course by its credit hours', () => {
  expect(gpa([{ credits: 4, points: 4 }, { credits: 3, points: 3.33 }, { credits: 3, points: 2 }])).toBeCloseTo(3.199)
  expect(gpa([])).toBeNull()
})

test('the GPA that is needed for a CGPA', () => {
  const done = [{ credits: 60, points: 3 }, { credits: 40, points: 3.5 }]
  expect(neededGpa(3.3, done, 130)).toBeCloseTo((3.3 * 130 - 320) / 30)
  expect(neededGpa(3.3, done, 100)).toBeNull()
})

test('a number that is needed is never rounded down', () => {
  expect([atLeast(71.01), atLeast(71), atLeast(35.51, 1)]).toEqual([72, 71, 35.6])
})
