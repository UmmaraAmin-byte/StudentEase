/** The text of an answer, read in the same way as in backend/app/services/assignment_file.py. */
export type Piece =
  | { kind: 'text' | 'code' | 'heading'; text: string }
  | { kind: 'list'; items: { mark: string; text: string }[] }
  | { kind: 'table'; rows: string[][] }

const row = /^\s*\|.*\|\s*$/
const rule = /^\s*\|(?:\s*:?-+:?\s*\|)+\s*$/

export function pieces(text: string): Piece[] {
  const found: Piece[] = []
  const lines = text.replaceAll('\r\n', '\n').split('\n')
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i]
    if (line.trim().startsWith('```')) {
      const code: string[] = []
      while (++i < lines.length && !lines[i].trim().startsWith('```')) code.push(lines[i])
      found.push({ kind: 'code', text: code.join('\n') })
    } else if (row.test(line)) {
      const rows = [line]
      while (i + 1 < lines.length && row.test(lines[i + 1])) rows.push(lines[++i])
      const cells = rows
        .filter((r) => !rule.test(r))
        .map((r) =>
          r
            .trim()
            .slice(1, -1)
            .split(/(?<!\\)\|/)
            .map((c) => c.trim().replaceAll('\\|', '|')),
        )
      if (cells.length) found.push({ kind: 'table', rows: cells })
    } else {
      const item = /^\s*(?:[-*•]|(\d{1,2}[.)]))\s+(.*)/.exec(line)
      const heading = /^\s*#{1,6}\s+(.*)/.exec(line)
      const last = found.at(-1)
      if (item) {
        const next = { mark: item[1] ?? '•', text: item[2] }
        if (last?.kind === 'list') last.items.push(next)
        else found.push({ kind: 'list', items: [next] })
      } else if (heading) found.push({ kind: 'heading', text: heading[1] })
      else if (line.trim()) found.push({ kind: 'text', text: line.trim() })
    }
  }
  return found
}

export type Bit = { kind: 'text' | 'bold' | 'code' | 'open'; text: string } | { kind: 'source'; number: number }

/** Words, **bold**, `code`, open "[Add: ...]" notes and source numbers such as [2]. */
export function bits(text: string): Bit[] {
  return text
    .split(/(\*\*[^*]+\*\*|`[^`\n]+`|\[Add: [^\]]+\]|(?<![\w\])])\[\d{1,3}\])/)
    .filter(Boolean)
    .map((t): Bit => {
      if (/^\*\*[^*]+\*\*$/.test(t)) return { kind: 'bold', text: t.slice(2, -2) }
      if (/^`[^`]+`$/.test(t)) return { kind: 'code', text: t.slice(1, -1) }
      if (t.startsWith('[Add: ')) return { kind: 'open', text: t.slice(6, -1) }
      const number = /^\[(\d{1,3})\]$/.exec(t)
      return number ? { kind: 'source', number: Number(number[1]) } : { kind: 'text', text: t }
    })
}

/** The source numbers in a text, each once, in their order. */
export function numbersIn(text: string): number[] {
  const found = pieces(text).flatMap((p) => {
    if (p.kind === 'code') return []
    if (p.kind === 'list') return p.items.flatMap((i) => bits(i.text))
    if (p.kind === 'table') return p.rows.flat().flatMap(bits)
    return bits(p.text)
  })
  return [...new Set(found.flatMap((b) => (b.kind === 'source' ? [b.number] : [])))]
}
