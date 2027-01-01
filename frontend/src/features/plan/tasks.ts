import type { StudyTask } from '../../lib/api'

export const activityNames: Record<StudyTask['activity'], string> = {
  read: 'Read',
  practice: 'Practise',
  revise: 'Revise',
  mock: 'Mock exam',
}

export const taskName = (task: Pick<StudyTask, 'activity' | 'topic'>) =>
  task.activity === 'mock' && !task.topic ? 'Mock exam' : `${activityNames[task.activity]}: ${task.topic ?? 'deleted topic'}`

export const startNames: Record<StudyTask['activity'], string> = {
  read: 'Start reading',
  practice: 'Start practising',
  revise: 'Start revising',
  mock: 'Set up the exam',
}

/** Where a task is done. A mock exam is set up on the tests page. */
export const taskPage = (courseId: string, task: Pick<StudyTask, 'id' | 'activity' | 'minutes'>) =>
  task.activity === 'mock'
    ? `/courses/${courseId}/tests?mode=mock&minutes=${task.minutes}`
    : `/courses/${courseId}/study/${task.id}`

export type Day = { day: string; tasks: StudyTask[]; minutes: number }

/** Tasks by day, in the order they came. Skipped ones take no time. */
export function byDay(tasks: StudyTask[]): Day[] {
  const days = new Map<string, Day>()
  for (const task of tasks) {
    const day = days.get(task.due_on) ?? { day: task.due_on, tasks: [], minutes: 0 }
    day.tasks.push(task)
    if (task.status !== 'skipped') day.minutes += task.minutes
    days.set(task.due_on, day)
  }
  return [...days.values()].sort((a, b) => a.day.localeCompare(b.day))
}
