import { expect, test } from 'vitest'

import type { Card, Topic, TopicMastery } from '../../lib/api'
import { sheetTopics } from './sheet'

const topic = (id: string, sources = 1, exam_weight: number | null = null) =>
  ({ id, name: id, exam_weight, sources: Array(sources).fill({ concept: 'c', quote: 'q' }) }) as Topic
const level = (topic_id: string, probability: number, enough = true) =>
  ({ topic_id, enough, now: { probability } }) as TopicMastery

test('the sheet starts with what needs work and leaves out topics without material', () => {
  const topics = [topic('strong'), topic('unknown'), topic('heavy', 5, 40), topic('weak'), topic('wrong'), topic('empty', 0)]
  const mastery = [level('strong', 0.9), level('weak', 0.3), level('unknown', 0.1, false)]
  const mistakes = [
    { topic_id: 'wrong', learned: false },
    { topic_id: 'strong', learned: true },
  ] as Card[]
  const sheet = sheetTopics(topics, mastery, mistakes)
  expect(sheet.map((t) => t.id)).toEqual(['weak', 'wrong', 'strong', 'heavy', 'unknown'])
  expect(sheet[0].percent).toBe(30)
  expect(sheet[4].percent).toBeNull()
  expect(sheet[3].sentences).toHaveLength(3)
  expect(sheet[2].mistakes).toEqual([])
})
