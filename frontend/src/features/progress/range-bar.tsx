/** A likely range with its middle, on a scale of 0 to 100. The numbers stand beside it as text. */
export function RangeBar({ low, mid, high, target }: { low: number; mid?: number | null; high: number; target?: number | null }) {
  return (
    <div aria-hidden className="relative h-3 rounded-full bg-page">
      <div
        className="absolute inset-y-0 rounded-full bg-brand/30"
        style={{ left: `${low}%`, right: `${100 - high}%` }}
      />
      {mid != null && (
        <div className="absolute -inset-y-0.5 w-1 -translate-x-1/2 rounded-full bg-brand" style={{ left: `${mid}%` }} />
      )}
      {target != null && (
        <div className="absolute -inset-y-1.5 w-0.5 -translate-x-1/2 bg-ink" style={{ left: `${target}%` }} />
      )}
    </div>
  )
}
