import { expect, test } from 'vitest'

import type { Assessment, CourseMarks } from '../../lib/api'
import { estimator, gains } from './estimates'
import { pieces } from './grades'

const all = pieces({
  lab_share: 0,
  parts: [
    { kind: 'quiz', name: 'Quizzes', weight: 50, marks: [{ got: 7, out_of: 10 }, { got: null, out_of: 10 }] },
    { kind: 'final', name: 'Final', weight: 50, marks: [{ got: null, out_of: 50 }] },
  ],
} as unknown as CourseMarks)
const [, quiz, final] = all
const done = (paper: string, marks: number) => ({ paper, marks, max_marks: 20, stage: 'finished' }) as Assessment

test('the best evidence is used first', () => {
  expect(estimator(all, [], null)(quiz).percent).toBeCloseTo(70)
  expect(estimator(all, [], null)(final).percent).toBeCloseTo(70)
  expect(estimator(all, [], 64)(final)).toEqual({ percent: 64, source: 'from your readiness score' })
  expect(estimator(all, [], 64)(quiz).percent).toBeCloseTo(70)
  const tests = [done('final', 15), done('final', 5), done('quiz', 20)]
  expect(estimator(all, tests, 64)(final).percent).toBe(75)
  expect(estimator(all, [], 64, 58)(final).percent).toBe(58)
  expect(estimator(all, [], 64, 58)(quiz).percent).toBeCloseTo(70)
  expect(estimator(all, tests, 64, 58)(final).percent).toBe(75)
  expect(estimator([quiz], [], null)(quiz).percent).toBe(60)
})

test('topics are sorted by the marks they can still add', () => {
  const part = (name: string, share: number, probability: number | null) => ({ topic_id: name, name, share, probability })
  const found = gains([part('known', 0.5, 0.95), part('new', 0.1, null), part('weak', 0.2, 0.4), part('so-so', 0.2, 0.8)], 50)
  expect(found.map((g) => [g.name, g.marks == null ? null : Math.round(g.marks * 10) / 10])).toEqual([
    ['weak', 5],
    ['so-so', 1],
    ['new', null],
  ])
})
