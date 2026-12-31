import type { Topic, TopicLink } from '../../lib/api'

export const NODE = { width: 208, height: 64, gapX: 72, gapY: 20 }

export type Placed = { topic: Topic; x: number; y: number }

/** Put each topic one column after the last topic it needs. Topics without links are apart. */
export function layoutMap(topics: Topic[], links: TopicLink[]) {
  const used = links.filter((l) => l.status !== 'rejected')
  const linked = new Set(used.flatMap((l) => [l.from_topic, l.to_topic]))
  const columns = new Map<string, number>()

  function column(id: string): number {
    const known = columns.get(id)
    if (known !== undefined) return known
    // The server refuses circles. This start value only stops a broken map from looping.
    columns.set(id, 0)
    const before = used.filter((l) => l.to_topic === id).map((l) => column(l.from_topic) + 1)
    const value = Math.max(0, ...before)
    columns.set(id, value)
    return value
  }

  const filled: number[] = []
  const placed = topics
    .filter((t) => linked.has(t.id))
    .map((topic): Placed => {
      const col = column(topic.id)
      const row = (filled[col] = (filled[col] ?? 0) + 1) - 1
      return { topic, x: col * (NODE.width + NODE.gapX), y: row * (NODE.height + NODE.gapY) }
    })
    // Keyboard order follows the learning order.
    .sort((a, b) => a.x - b.x || a.y - b.y)
  return {
    placed,
    links: used,
    apart: topics.filter((t) => !linked.has(t.id)),
    width: filled.length * (NODE.width + NODE.gapX) - NODE.gapX,
    height: Math.max(0, ...filled) * (NODE.height + NODE.gapY),
  }
}

/** Topics in order, each followed by its parts. */
export function withParts(topics: Topic[]): { topic: Topic; isPart: boolean }[] {
  const ids = new Set(topics.map((t) => t.id))
  return topics
    .filter((t) => !t.parent_id || !ids.has(t.parent_id))
    .flatMap((topic) => [
      { topic, isPart: false },
      ...topics.filter((t) => t.parent_id === topic.id).map((t) => ({ topic: t, isPart: true })),
    ])
}
