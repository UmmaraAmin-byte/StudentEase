import { Fragment } from 'react'

import { cn } from '../../lib/cn'
import { bits, pieces, type Piece } from './text'

/** An answer as it will look. Paragraphs without a source are marked, so that they get checked. */
export function AnswerText({ text, known, mark }: { text: string; known: number[]; mark: boolean }) {
  return (
    <div className="space-y-3">
      {pieces(text).map((p, i) => (
        <PieceView key={i} piece={p} known={known} mark={mark} />
      ))}
    </div>
  )
}

function PieceView({ piece, known, mark }: { piece: Piece; known: number[]; mark: boolean }) {
  if (piece.kind === 'code')
    return (
      <pre tabIndex={0} className="overflow-x-auto rounded-lg bg-page p-4 text-sm">
        <code>{piece.text}</code>
      </pre>
    )
  if (piece.kind === 'heading')
    return (
      <p className="font-bold">
        <Words text={piece.text} known={known} />
      </p>
    )
  if (piece.kind === 'list')
    return (
      <ul className="space-y-1">
        {piece.items.map((item, i) => (
          <li key={i} className="flex gap-3">
            <span aria-hidden={item.mark === '•'} className="min-w-5 text-right">
              {item.mark}
            </span>
            <span className="min-w-0 max-w-prose wrap-anywhere">
              <Words text={item.text} known={known} />
            </span>
          </li>
        ))}
      </ul>
    )
  if (piece.kind === 'table')
    return (
      <div tabIndex={0} role="region" aria-label="Table" className="overflow-x-auto">
        <table className="border-collapse text-left">
          <tbody>
            {piece.rows.map((row, r) => (
              <tr key={r}>
                {row.map((cell, c) => {
                  const Cell = r ? 'td' : 'th'
                  return (
                    <Cell key={c} className="border border-line px-3 py-1.5 align-top">
                      <Words text={cell} known={known} />
                    </Cell>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    )
  const found = bits(piece.text)
  const open = found.every((b) => b.kind === 'open' || (b.kind === 'text' && !b.text.trim()))
  const bare = mark && !open && !found.some((b) => b.kind === 'source')
  return (
    <div className={cn(bare && 'border-l-4 border-dashed border-field pl-3')}>
      <p className="max-w-prose wrap-anywhere">
        <Words text={piece.text} known={known} />
      </p>
      {bare && <p className="text-sm text-muted">Not from your documents</p>}
    </div>
  )
}

function Words({ text, known }: { text: string; known: number[] }) {
  return bits(text).map((bit, i) => {
    if (bit.kind === 'bold') return <strong key={i}>{bit.text}</strong>
    if (bit.kind === 'code')
      return (
        <code key={i} className="rounded bg-page px-1">
          {bit.text}
        </code>
      )
    if (bit.kind === 'open')
      return (
        <mark key={i} className="rounded bg-mark/60 px-1 font-semibold text-ink">
          Add: {bit.text}
        </mark>
      )
    if (bit.kind === 'source')
      return (
        <span key={i} className={cn('font-semibold', known.includes(bit.number) ? 'text-brand' : 'text-danger')}>
          [{bit.number}]
        </span>
      )
    return <Fragment key={i}>{bit.text}</Fragment>
  })
}
