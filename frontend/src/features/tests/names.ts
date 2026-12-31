import type { Assessment, Question, QuestionType } from '../../lib/api'

export const typeNames: Record<QuestionType, string> = {
  mcq: 'Multiple choice',
  true_false: 'True or false',
  blank: 'Fill in the blank',
  short: 'Short answer',
  scenario: 'Scenario',
  programming: 'Programming',
  long: 'Long answer',
}

export const modeNames: Record<Assessment['mode'], string> = {
  quiz: 'Practice quiz',
  diagnostic: 'Diagnostic test',
  mock: 'Mock exam',
}

export const levelNames: Record<Question['level'], string> = {
  easy: 'Easy',
  medium: 'Medium',
  difficult: 'Difficult',
}

export const percent = (marks: number, max: number) => (max ? Math.round((100 * marks) / max) : 0)

export const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

/** "1:05:09" or "4:59". */
export function clock(seconds: number): string {
  const s = Math.max(0, Math.ceil(seconds))
  const pad = (n: number) => String(n).padStart(2, '0')
  const minutes = Math.floor(s / 60)
  return minutes >= 60
    ? `${Math.floor(minutes / 60)}:${pad(minutes % 60)}:${pad(s % 60)}`
    : `${minutes}:${pad(s % 60)}`
}
