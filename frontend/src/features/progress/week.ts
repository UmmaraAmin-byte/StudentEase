import type { TopicMastery } from '../../lib/api'

const WEEK = 7 * 86_400_000
const SMALL = 5 // points. Less is noise.

/** Topics whose estimate moved in the last 7 days, the largest moves first. */
export function weekChanges(topics: TopicMastery[], now = Date.now()) {
  const moves = topics.flatMap((t) => {
    if (!t.enough || !t.now) return []
    const before = t.history.filter((h) => Date.parse(h.predicted_at) <= now - WEEK).at(-1) ?? t.history[0]
    if (!before || Date.parse(t.now.predicted_at) < now - WEEK) return []
    const change = Math.round(t.now.probability * 100) - Math.round(before.probability * 100)
    return Math.abs(change) < SMALL ? [] : [{ id: t.topic_id, name: t.name, change }]
  })
  const up = moves.filter((m) => m.change > 0).sort((a, b) => b.change - a.change)
  const down = moves.filter((m) => m.change < 0).sort((a, b) => a.change - b.change)
  return { up, down }
}
