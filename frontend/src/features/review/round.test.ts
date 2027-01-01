import { expect, test } from 'vitest'

import type { Card } from '../../lib/api'
import { after, startRound } from './round'

const card = (id: string) => ({ question_id: id }) as Card

test('a card that was not known comes again at the end of the round', () => {
  let round = startRound([card('a'), card('b')])
  round = after(round, false)
  expect(round.left.map((c) => c.question_id)).toEqual(['b', 'a'])
  round = after(after(round, true), false)
  expect(round.left.map((c) => c.question_id)).toEqual(['a'])
  round = after(round, true)
  expect(round).toEqual({ left: [], known: 2, repeated: ['a'] })
})
