import { type KeyboardEvent, type PointerEvent, useCallback, useState } from 'react'

import type { TrainingRun } from '../../lib/api'

type Point = NonNullable<TrainingRun['result']>['curve'][number]

const [H, LEFT, RIGHT, TOP, BOTTOM] = [230, 48, 12, 12, 42]

/** How the error falls while the model learns. The dashed line also names the other students. */
export function ErrorCurve({ points, chosen }: { points: Point[]; chosen: number }) {
  // Drawn at its real width, so the text keeps its size on a phone.
  const [W, setWidth] = useState(640)
  const measure = useCallback((figure: HTMLElement | null) => {
    if (!figure) return
    const watcher = new ResizeObserver(([entry]) => setWidth(Math.max(240, entry.contentRect.width)))
    watcher.observe(figure)
    return () => watcher.disconnect()
  }, [])
  const [shown, setShown] = useState<number | null>(null)
  const values = points.flatMap((p) => [p.seen, p.unseen])
  const [least, most] = [Math.min(...values), Math.max(...values)]
  const room = (most - least || 0.01) * 0.1
  const [bottom, top] = [least - room, most + room]
  const last = points.at(-1)!.round
  const x = (round: number) => LEFT + ((round - 1) / (last - 1 || 1)) * (W - LEFT - RIGHT)
  const y = (error: number) => TOP + ((top - error) / (top - bottom)) * (H - TOP - BOTTOM)
  const line = (key: 'seen' | 'unseen') => points.map((p) => `${x(p.round)},${y(p[key])}`).join(' ')
  const nearest = (round: number) =>
    points.reduce((best, p, i) => (Math.abs(p.round - round) < Math.abs(points[best].round - round) ? i : best), 0)
  const on = points[shown ?? nearest(chosen)]

  function find(event: PointerEvent<SVGSVGElement>) {
    const box = event.currentTarget.getBoundingClientRect()
    const at = ((event.clientX - box.left) / box.width) * W
    setShown(nearest(1 + ((at - LEFT) / (W - LEFT - RIGHT)) * (last - 1)))
  }
  function step(event: KeyboardEvent) {
    const by = { ArrowLeft: -1, ArrowRight: 1 }[event.key]
    if (!by) return
    event.preventDefault()
    setShown(Math.min(points.length - 1, Math.max(0, (shown ?? nearest(chosen)) + by)))
  }

  return (
    <figure ref={measure} className="mt-5 max-w-2xl">
      <figcaption className="font-semibold">The error after each round of training</figcaption>
      <ul className="mt-1 flex flex-wrap gap-x-6 text-sm text-muted">
        <li className="flex items-center gap-2">
          <span aria-hidden className="w-6 border-t-2 border-brand" /> Students it has not seen
        </li>
        <li className="flex items-center gap-2">
          <span aria-hidden className="w-6 border-t-2 border-dashed border-field" /> Students it learns from
        </li>
      </ul>
      <p aria-live="polite" className="min-h-6 text-sm text-muted tabular-nums">
        Round {on.round}: {on.unseen.toFixed(4)} for students it has not seen, {on.seen.toFixed(4)} for the others
      </p>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        tabIndex={0}
        aria-label={`For students it has not seen, the error goes from ${points[0].unseen.toFixed(4)} to ${points[nearest(chosen)].unseen.toFixed(4)} in round ${chosen}, where the training stops. Arrow keys show every step.`}
        className="w-full touch-pan-y"
        onPointerMove={find}
        onPointerDown={find}
        onPointerLeave={() => setShown(null)}
        onKeyDown={step}
      >
        {[0, 0.5, 1].map((part) => {
          const value = bottom + part * (top - bottom)
          return (
            <g key={part}>
              <line x1={LEFT} x2={W - RIGHT} y1={y(value)} y2={y(value)} className="stroke-line" />
              <text x={LEFT - 6} y={y(value) + 4} textAnchor="end" className="fill-muted text-[12px]">
                {value.toFixed(3)}
              </text>
            </g>
          )
        })}
        <line x1={x(chosen)} x2={x(chosen)} y1={TOP} y2={H - BOTTOM} className="stroke-ink" strokeDasharray="2 4" />
        <text
          x={x(chosen) + (chosen > last / 2 ? -6 : 6)}
          y={TOP + 12}
          textAnchor={chosen > last / 2 ? 'end' : 'start'}
          className="fill-ink text-[12px]"
        >
          Stops at round {chosen}
        </text>
        <polyline points={line('seen')} fill="none" strokeWidth={2} strokeDasharray="6 4" className="stroke-field" />
        <polyline points={line('unseen')} fill="none" strokeWidth={2} strokeLinejoin="round" className="stroke-brand" />
        {shown != null && <line x1={x(on.round)} x2={x(on.round)} y1={TOP} y2={H - BOTTOM} className="stroke-field" />}
        <circle cx={x(on.round)} cy={y(on.seen)} r={4} strokeWidth={2} className="fill-field stroke-surface" />
        <circle cx={x(on.round)} cy={y(on.unseen)} r={5} strokeWidth={2} className="fill-brand stroke-surface" />
        <text x={LEFT} y={H - 22} className="fill-muted text-[12px]">
          1
        </text>
        <text x={W - RIGHT} y={H - 22} textAnchor="end" className="fill-muted text-[12px]">
          {last}
        </text>
        <text x={(LEFT + W - RIGHT) / 2} y={H - 6} textAnchor="middle" className="fill-muted text-[12px]">
          Round
        </text>
      </svg>
    </figure>
  )
}
