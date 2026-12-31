import { expect, test } from 'vitest'

import type { StudyTask } from '../../lib/api'
import { byDay, taskName } from './tasks'

const task = (due_on: string, minutes: number, status: StudyTask['status'] = 'todo') =>
  ({ due_on, minutes, status, activity: 'read', topic: 'Testing' }) as StudyTask

test('tasks are grouped by day and skipped ones take no time', () => {
  const days = byDay([task('2027-01-10', 30), task('2027-01-09', 15), task('2027-01-10', 20, 'skipped')])
  expect(days.map((d) => [d.day, d.tasks.length, d.minutes])).toEqual([
    ['2027-01-09', 1, 15],
    ['2027-01-10', 2, 30],
  ])
})

test('a task is named after its topic', () => {
  expect(taskName({ activity: 'practice', topic: 'Testing' })).toBe('Practise: Testing')
  expect(taskName({ activity: 'mock', topic: null })).toBe('Mock exam')
  expect(taskName({ activity: 'read', topic: null })).toBe('Read: deleted topic')
})
