import type { Card, Topic, TopicMastery } from '../../lib/api'

const TOPICS = 12
const SENTENCES = 3
const MISTAKES = 2

/** The topics for the sheet. Measured weak ones come first, then the heaviest of the others. */
export function sheetTopics(topics: Topic[], mastery: TopicMastery[], mistakes: Card[]) {
  const known = new Map(mastery.map((m) => [m.topic_id, m.enough && m.now ? m.now.probability : null]))
  return topics
    .filter((t) => t.sources.length > 0)
    .map((t) => {
      const chance = known.get(t.id) ?? null
      const wrong = mistakes.filter((m) => m.topic_id === t.id && !m.learned)
      return {
        id: t.id,
        name: t.name,
        weight: t.exam_weight ?? 0,
        percent: chance === null ? null : Math.round(chance * 100),
        // A topic with mistakes but too few answers for an estimate still needs attention.
        order: chance ?? (wrong.length ? 0.5 : 1.1),
        sentences: t.sources.slice(0, SENTENCES),
        mistakes: wrong.slice(0, MISTAKES),
      }
    })
    .sort((a, b) => a.order - b.order || b.weight - a.weight)
    .slice(0, TOPICS)
}
