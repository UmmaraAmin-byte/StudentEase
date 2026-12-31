import { type PointerEvent, useCallback, useState } from 'react'

import type { Readiness } from '../../lib/api'
import { formatShortDay } from '../../lib/dates'

type Point = Readiness['history'][number]

const [H, LEFT, RIGHT, TOP, BOTTOM] = [220, 34, 44, 12, 26]

/** The score after each test, with its likely range. One measure, so one color and no legend. */
export function ReadinessChart({ points, target }: { points: Point[]; target: number | null }) {
  // Drawn at its real width, so the text keeps its size on a phone.
  const [W, setWidth] = useState(640)
  const measure = useCallback((figure: HTMLElement | null) => {
    if (!figure) return
    const watcher = new ResizeObserver(([entry]) => setWidth(Math.max(240, entry.contentRect.width)))
    watcher.observe(figure)
    return () => watcher.disconnect()
  }, [])
  const [shown, setShown] = useState<number | null>(null)
  const times = points.map((p) => Date.parse(p.created_at))
  const [from, to] = [times[0], times.at(-1)!]
  const x = (i: number) => LEFT + ((times[i] - from) / (to - from || 1)) * (W - LEFT - RIGHT)
  const y = (score: number) => TOP + (1 - score / 100) * (H - TOP - BOTTOM)
  const line = points.map((p, i) => `${x(i)},${y(p.score!)}`).join(' ')
  const range = [
    ...points.map((p, i) => `${x(i)},${y(p.high)}`),
    ...points.map((p, i) => `${x(i)},${y(p.low)}`).reverse(),
  ].join(' ')
  const last = points.length - 1
  const on = shown == null ? null : points[shown]

  function find(event: PointerEvent<SVGSVGElement>) {
    const box = event.currentTarget.getBoundingClientRect()
    const at = ((event.clientX - box.left) / box.width) * W
    setShown(points.reduce((best, _, i) => (Math.abs(x(i) - at) < Math.abs(x(best) - at) ? i : best), 0))
  }

  return (
    <figure ref={measure} className="mt-6 max-w-2xl">
      <figcaption className="font-semibold">Readiness after each test</figcaption>
      <p aria-hidden className="min-h-6 text-sm text-muted tabular-nums">
        {on
          ? `${formatShortDay(on.created_at)}: ${Math.round(on.score!)}, likely ${Math.round(on.low)} to ${Math.round(on.high)}`
          : 'The shaded area is the likely range.'}
      </p>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label={`From ${Math.round(points[0].score!)} to ${Math.round(points[last].score!)}. The table below has every value.`}
        className="w-full touch-pan-y"
        onPointerMove={find}
        onPointerDown={find}
        onPointerLeave={() => setShown(null)}
      >
        {[0, 50, 100].map((n) => (
          <g key={n}>
            <line x1={LEFT} x2={W - RIGHT} y1={y(n)} y2={y(n)} className="stroke-line" />
            <text x={LEFT - 8} y={y(n) + 4} textAnchor="end" className="fill-muted text-[12px]">
              {n}
            </text>
          </g>
        ))}
        <polygon points={range} className="fill-brand/15" />
        {target != null && (
          <>
            <line x1={LEFT} x2={W - RIGHT} y1={y(target)} y2={y(target)} strokeDasharray="4 4" className="stroke-ink" />
            <text x={LEFT + 4} y={y(target) - 5} className="fill-ink text-[12px]">
              Target
            </text>
          </>
        )}
        <polyline points={line} fill="none" strokeWidth={2} strokeLinejoin="round" className="stroke-brand" />
        {shown != null && (
          <line x1={x(shown)} x2={x(shown)} y1={TOP} y2={H - BOTTOM} className="stroke-field" />
        )}
        <circle
          cx={x(shown ?? last)}
          cy={y(points[shown ?? last].score!)}
          r={5}
          strokeWidth={2}
          className="fill-brand stroke-surface"
        />
        <text x={x(last) + 10} y={y(points[last].score!) + 5} className="fill-ink text-[15px] font-bold">
          {Math.round(points[last].score!)}
        </text>
        <text x={LEFT} y={H - 6} className="fill-muted text-[12px]">
          {formatShortDay(points[0].created_at)}
        </text>
        {formatShortDay(points[0].created_at) !== formatShortDay(points[last].created_at) && (
          <text x={W - RIGHT} y={H - 6} textAnchor="end" className="fill-muted text-[12px]">
            {formatShortDay(points[last].created_at)}
          </text>
        )}
      </svg>
      <details className="print:hidden">
        <summary className="min-h-11 cursor-pointer font-semibold text-brand">Show as a table</summary>
        <table className="w-full text-left tabular-nums">
          <thead className="text-sm text-muted">
            <tr>
              <th className="py-1 font-semibold">Day</th>
              <th className="py-1 font-semibold">Score</th>
              <th className="py-1 font-semibold">Likely range</th>
            </tr>
          </thead>
          <tbody>
            {points.map((p) => (
              <tr key={p.created_at} className="border-t border-line">
                <td className="py-1">{formatShortDay(p.created_at)}</td>
                <td className="py-1">{Math.round(p.score!)}</td>
                <td className="py-1">
                  {Math.round(p.low)} to {Math.round(p.high)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  )
}
