import { useQuery } from '@tanstack/react-query'
import { AlertTriangle } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router'

import { Button } from '../../components/ui/button'
import { Dialog } from '../../components/ui/dialog'
import { Empty, FormError, LoadError, Loading } from '../../components/ui/states'
import { api, call, type Topic, type TopicMap } from '../../lib/api'
import { cn } from '../../lib/cn'
import { useCourse } from '../courses/queries'
import { layoutMap, NODE, withParts } from './layout'
import { useBuildMap, useTopicMap } from './queries'
import { coverageNames, TopicDetails, TopicForm } from './topic-details'

const count = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

export function TopicsPage() {
  const { courseId = '' } = useParams()
  const course = useCourse(courseId)
  const map = useTopicMap(courseId)
  const build = useBuildMap(courseId)
  const consents = useQuery({ queryKey: ['consents'], queryFn: () => call(api.GET('/api/v1/me/consents')) })
  const [view, setView] = useState<'map' | 'list'>(() =>
    window.matchMedia('(min-width: 768px)').matches ? 'map' : 'list',
  )
  const [selected, setSelected] = useState<string | null>(null)
  const [adding, setAdding] = useState(false)

  const error = course.error ?? map.error
  if (error) return <LoadError error={error} onRetry={() => (course.error ? course : map).refetch()} />
  if (!course.data || !map.data) return <Loading label="Loading topics…" />

  const { topics, status } = map.data
  const working = status === 'queued' || status === 'processing'
  const missing = topics.filter((t) => t.coverage === 'missing').length
  const conflicts = topics.reduce((sum, t) => sum + t.conflicts.length, 0)
  const open = topics.find((t) => t.id === selected)
  const allowed = consents.data?.ai_available && consents.data.course_llm

  return (
    <>
      <Link to={`/courses/${courseId}`} className="font-semibold text-brand underline wrap-anywhere">
        Back to {course.data.title}
      </Link>
      <div className="mt-3 flex flex-wrap items-start justify-between gap-4">
        <h1 className="text-4xl font-extrabold tracking-tight">Topics</h1>
        <div className="flex flex-wrap gap-3">
          <Button variant="secondary" onClick={() => setAdding(true)}>
            Add topic
          </Button>
          {allowed && (
            <Button busy={build.isPending || working} onClick={() => build.mutate()}>
              {working ? 'Reading your documents…' : topics.length ? 'Refresh map' : 'Build topic map'}
            </Button>
          )}
        </div>
      </div>

      <div className="my-6 space-y-3">
        <FormError error={build.error ?? (map.data.error ? new Error(map.data.error) : null)} />
        {working && <p role="status">This takes a minute or two. You can leave this page.</p>}
        {consents.data && !consents.data.ai_available && (
          <p>The AI service is not set up on this server yet. You can still add topics yourself.</p>
        )}
        {consents.data?.ai_available && !consents.data.course_llm && (
          <p>
            Topics are found by Google Gemini, which needs your permission to read passages of your
            documents.{' '}
            <Link to="/profile" className="font-semibold text-brand underline">
              Choose in your profile
            </Link>
          </p>
        )}
        {map.data.outdated && !working && <p>Your documents changed after this map was built. Refresh it.</p>}
        {map.data.built_at && !map.data.from_syllabus && (
          <p>
            No syllabus was found, so these topics come from headings. For a better map, upload the
            syllabus and set its type to “Syllabus”.
          </p>
        )}
      </div>

      {topics.length === 0 ? (
        !working && (
          <Empty title="No topics yet">
            Upload your syllabus and lectures, then build the map to see what to learn first and what
            is missing.
          </Empty>
        )
      ) : (
        <>
          <div className="mb-4 flex flex-wrap items-center justify-between gap-4">
            <p className="font-semibold">
              {count(topics.length, 'topic', 'topics')}
              {missing > 0 && `, ${missing} without material`}
              {conflicts > 0 && `, ${count(conflicts, 'possible conflict', 'possible conflicts')}`}
            </p>
            <div role="group" aria-label="Show topics as" className="flex gap-2">
              {(['map', 'list'] as const).map((v) => (
                <Button
                  key={v}
                  variant={view === v ? 'secondary' : 'quiet'}
                  aria-pressed={view === v}
                  onClick={() => setView(v)}
                >
                  {v === 'map' ? 'Map' : 'List'}
                </Button>
              ))}
            </div>
          </div>
          {view === 'map' ? (
            <MapView map={map.data} onSelect={setSelected} />
          ) : (
            <ListView topics={topics} onSelect={setSelected} />
          )}
        </>
      )}

      <Dialog open={adding} onClose={() => setAdding(false)} title="Add topic">
        <TopicForm courseId={courseId} onDone={() => setAdding(false)} />
      </Dialog>
      {open && (
        <TopicDetails key={open.id} courseId={courseId} map={map.data} topic={open} onClose={() => setSelected(null)} />
      )}
    </>
  )
}

const box: Record<Topic['coverage'], string> = {
  covered: 'border-brand',
  in_parts: 'border-brand',
  thin: 'border-dashed border-field',
  missing: 'border-dashed border-danger',
}

function Node({ topic, onSelect, className, style }: {
  topic: Topic
  onSelect: (id: string) => void
  className?: string
  style?: React.CSSProperties
}) {
  return (
    <button
      type="button"
      onClick={() => onSelect(topic.id)}
      style={{ width: NODE.width, height: NODE.height, ...style }}
      className={cn(
        'rounded-lg border-2 bg-surface px-3 text-left leading-tight hover:bg-page',
        box[topic.coverage],
        className,
      )}
    >
      <span className="line-clamp-2 text-sm font-semibold wrap-anywhere">{topic.name}</span>
      <span className="flex items-center gap-1 text-xs text-muted">
        {coverageNames[topic.coverage]}
        {topic.conflicts.length > 0 && (
          <AlertTriangle role="img" aria-label="Possible conflict" className="size-3.5 text-danger" />
        )}
      </span>
    </button>
  )
}

function MapView({ map, onSelect }: { map: TopicMap; onSelect: (id: string) => void }) {
  const { placed, links, apart, width, height } = layoutMap(map.topics, map.links)
  const at = new Map(placed.map((p) => [p.topic.id, p]))
  return (
    <div className="space-y-8">
      {placed.length > 0 && (
        <section aria-label="Topics in learning order">
          <p className="mb-3 text-sm text-muted">
            Start on the left. A dashed line is an AI suggestion you have not checked.
          </p>
          <div className="overflow-x-auto rounded-2xl border border-line bg-surface p-6">
            <div className="relative" style={{ width, height }}>
              <svg aria-hidden width={width} height={height} className="absolute inset-0 text-field">
                <defs>
                  <marker id="arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
                    <path d="M0 0L8 4L0 8z" fill="currentColor" />
                  </marker>
                </defs>
                {links.map((l) => {
                  const from = at.get(l.from_topic)
                  const to = at.get(l.to_topic)
                  if (!from || !to) return null
                  const [x1, y1] = [from.x + NODE.width, from.y + NODE.height / 2]
                  const [x2, y2] = [to.x - 2, to.y + NODE.height / 2]
                  const bend = NODE.gapX / 2
                  return (
                    <path
                      key={l.id}
                      d={`M${x1} ${y1}C${x1 + bend} ${y1} ${x2 - bend} ${y2} ${x2} ${y2}`}
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.5"
                      strokeDasharray={l.status === 'inferred' ? '5 4' : undefined}
                      markerEnd="url(#arrow)"
                    />
                  )
                })}
              </svg>
              {placed.map((p) => (
                <Node key={p.topic.id} topic={p.topic} onSelect={onSelect} className="absolute" style={{ left: p.x, top: p.y }} />
              ))}
            </div>
          </div>
        </section>
      )}
      {apart.length > 0 && (
        <section>
          <h2 className="mb-3 text-xl font-bold">{placed.length ? 'Learn in any order' : 'All topics'}</h2>
          <div className="flex flex-wrap gap-4">
            {apart.map((t) => (
              <Node key={t.id} topic={t} onSelect={onSelect} />
            ))}
          </div>
        </section>
      )}
    </div>
  )
}

function ListView({ topics, onSelect }: { topics: Topic[]; onSelect: (id: string) => void }) {
  return (
    <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
      {withParts(topics).map(({ topic, isPart }) => (
        <li key={topic.id}>
          <button
            type="button"
            onClick={() => onSelect(topic.id)}
            className={cn('flex min-h-14 w-full flex-wrap items-center gap-x-4 px-4 py-2 text-left hover:bg-page', isPart && 'pl-10')}
          >
            <span className="min-w-40 flex-1 font-semibold wrap-anywhere">{topic.name}</span>
            {topic.exam_weight !== null && <span className="text-sm">{topic.exam_weight}% of exam</span>}
            <span className={cn('text-sm text-muted', topic.coverage === 'missing' && 'font-semibold text-danger')}>
              {coverageNames[topic.coverage]}
              {topic.conflicts.length > 0 && ', possible conflict'}
            </span>
          </button>
        </li>
      ))}
    </ul>
  )
}
