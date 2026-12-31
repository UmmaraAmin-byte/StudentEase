import { expect, test } from 'vitest'

import type { Topic, TopicLink } from '../../lib/api'
import { layoutMap, withParts } from './layout'

const topic = (id: string, parent_id: string | null = null) => ({ id, name: id, parent_id }) as Topic
const link = (from_topic: string, to_topic: string, status = 'inferred') =>
  ({ id: from_topic + to_topic, from_topic, to_topic, status }) as TopicLink

test('a topic comes after everything it needs', () => {
  const map = layoutMap(
    ['c', 'b', 'a', 'x'].map((id) => topic(id)),
    [link('a', 'b'), link('b', 'c'), link('a', 'c'), link('x', 'a', 'rejected')],
  )
  expect(map.placed.map((p) => p.topic.id)).toEqual(['a', 'b', 'c'])
  expect(new Set(map.placed.map((p) => p.x)).size).toBe(3)
  expect(map.apart.map((t) => t.id)).toEqual(['x'])
})

test('two topics in one column do not overlap', () => {
  const { placed } = layoutMap([topic('a'), topic('b'), topic('c')], [link('a', 'b'), link('a', 'c')])
  expect(new Set(placed.map((p) => `${p.x},${p.y}`)).size).toBe(3)
})

test('parts follow their topic', () => {
  const rows = withParts([topic('unit'), topic('other'), topic('part', 'unit'), topic('lost', 'gone')])
  expect(rows.map((r) => [r.topic.id, r.isPart])).toEqual([
    ['unit', false],
    ['part', true],
    ['other', false],
    ['lost', false],
  ])
})
