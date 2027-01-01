import type { Card } from '../../lib/api'

/** One round. A card that was not known comes again at the end, until it is known. */
export type Round = { left: Card[]; known: number; repeated: string[] }

export const cardId = (card: Card) => card.question_id ?? `${card.topic_id}/${card.chunk_id}`

export const startRound = (cards: Card[]): Round => ({ left: cards, known: 0, repeated: [] })

export function after(round: Round, right: boolean): Round {
  const [card, ...rest] = round.left
  if (right) return { ...round, left: rest, known: round.known + 1 }
  const id = cardId(card)
  return {
    ...round,
    left: [...rest, card],
    repeated: round.repeated.includes(id) ? round.repeated : [...round.repeated, id],
  }
}
