import type { FormEvent } from 'react'
import { useState } from 'react'
import { Link } from 'react-router'

import { Button } from '../../components/ui/button'
import { ConfirmDialog, Dialog } from '../../components/ui/dialog'
import { TextField } from '../../components/ui/field'
import { fieldErrors, FormError } from '../../components/ui/states'
import type { PassageRef, Topic, TopicLink, TopicMap } from '../../lib/api'
import { formText } from '../../lib/form'
import { useDecideLink, useDismissConflict, useRemoveTopic, useSaveTopic } from './queries'

export const coverageNames: Record<Topic['coverage'], string> = {
  covered: 'Covered',
  thin: 'Little material',
  missing: 'No material',
  in_parts: 'See its parts',
}

export function TopicForm({ courseId, topic, onDone }: { courseId: string; topic?: Topic; onDone: () => void }) {
  const save = useSaveTopic(courseId, topic?.id, onDone)
  const errors = fieldErrors(save.error)

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const weight = formText(form, 'exam_weight')
    save.mutate({ name: formText(form, 'name'), exam_weight: weight ? Number(weight) : null })
  }

  return (
    <form onSubmit={submit} className="space-y-5">
      <FormError error={save.error} />
      <TextField label="Topic name" name="name" required minLength={2} maxLength={200} defaultValue={topic?.name} error={errors.name} />
      <TextField
        label="Share of the exam, % (optional)"
        name="exam_weight"
        type="number"
        min={0}
        max={100}
        step="any"
        defaultValue={topic?.exam_weight ?? ''}
        error={errors.exam_weight}
      />
      <Button type="submit" busy={save.isPending} className="w-full">
        {topic ? 'Save topic' : 'Add topic'}
      </Button>
    </form>
  )
}

type Props = { courseId: string; map: TopicMap; topic: Topic; onClose: () => void }

export function TopicDetails({ courseId, map, topic, onClose }: Props) {
  const [mode, setMode] = useState<'view' | 'edit' | 'remove'>('view')
  const remove = useRemoveTopic(onClose)
  const dismiss = useDismissConflict()
  const names = new Map(map.topics.map((t) => [t.id, t.name]))
  const needs = map.links.filter((l) => l.to_topic === topic.id)
  const leads = map.links.filter((l) => l.from_topic === topic.id)

  if (mode === 'edit')
    return (
      <Dialog open onClose={onClose} title="Edit topic">
        <TopicForm courseId={courseId} topic={topic} onDone={() => setMode('view')} />
      </Dialog>
    )
  if (mode === 'remove')
    return (
      <ConfirmDialog
        open
        onClose={() => setMode('view')}
        title="Remove this topic?"
        description={`“${topic.name}” leaves the map and does not return when the map is refreshed. Your documents stay.`}
        action="Remove topic"
        busy={remove.isPending}
        error={remove.error}
        onConfirm={() => remove.mutate(topic.id)}
      />
    )

  return (
    <Dialog open onClose={onClose} title={topic.name}>
      <div className="space-y-6">
        <p>
          {coverageNames[topic.coverage]}
          {topic.exam_weight !== null && ` · ${topic.exam_weight}% of the exam`}
        </p>

        {topic.conflicts.map((c) => (
          <section key={c.id} className="rounded-lg bg-page p-4">
            <h3 className="text-lg font-bold">These passages may disagree</h3>
            <p className="mt-1">{c.explanation}</p>
            <Passage courseId={courseId} passage={c.first} />
            <Passage courseId={courseId} passage={c.second} />
            <FormError error={dismiss.error} />
            <Button variant="secondary" className="mt-3" busy={dismiss.isPending} onClick={() => dismiss.mutate(c.id)}>
              I checked this
            </Button>
          </section>
        ))}

        <section>
          <h3 className="text-lg font-bold">Where to learn it</h3>
          {topic.sources.length === 0 && (
            <p className="mt-1 text-muted">
              {topic.coverage === 'in_parts'
                ? 'The material is listed under the parts of this topic.'
                : 'No passage in your documents explains this topic. Upload something that covers it.'}
            </p>
          )}
          <ul>
            {topic.sources.map((s, i) => (
              <li key={i}>
                <Passage courseId={courseId} passage={s} title={s.concept} />
              </li>
            ))}
          </ul>
        </section>

        {needs.length > 0 && <Links title="Learn first" links={needs} name={(l) => names.get(l.from_topic)} />}
        {leads.length > 0 && <Links title="Needed for" links={leads} name={(l) => names.get(l.to_topic)} />}

        <div className="flex flex-wrap gap-3">
          <Button variant="secondary" onClick={() => setMode('edit')}>
            Edit topic
          </Button>
          <Button variant="quiet" className="text-danger" onClick={() => setMode('remove')}>
            Remove
          </Button>
        </div>
      </div>
    </Dialog>
  )
}

function Passage({ courseId, passage, title }: { courseId: string; passage: PassageRef; title?: string }) {
  return (
    <div className="mt-3 border-l-4 border-line pl-3 wrap-anywhere">
      {title && <p className="font-semibold">{title}</p>}
      <p>“{passage.quote}”</p>
      <Link
        to={`/courses/${courseId}/materials/${passage.material_id}?page=${passage.page_no}`}
        className="text-sm font-semibold text-brand underline"
      >
        {passage.material_name}, {passage.page_label}
      </Link>
    </div>
  )
}

type LinksProps = { title: string; links: TopicLink[]; name: (link: TopicLink) => string | undefined }

function Links({ title, links, name }: LinksProps) {
  const decide = useDecideLink()
  return (
    <section>
      <h3 className="text-lg font-bold">{title}</h3>
      <FormError error={decide.error} />
      <ul className="divide-y divide-line">
        {links.map((l) => (
          <li key={l.id} className="py-2">
            <p className={l.status === 'rejected' ? 'text-muted line-through' : 'font-semibold'}>{name(l)}</p>
            <p className="text-sm text-muted">
              {l.reason}
              {l.status === 'inferred' && ' (suggested by AI)'}
            </p>
            <div className="-ml-4 flex flex-wrap">
              {l.status !== 'confirmed' && (
                <Button
                  variant="quiet"
                  aria-label={`${name(l)} is right`}
                  disabled={decide.isPending}
                  onClick={() => decide.mutate({ id: l.id, agrees: true })}
                >
                  Right
                </Button>
              )}
              {l.status !== 'rejected' && (
                <Button
                  variant="quiet"
                  aria-label={`${name(l)} is wrong`}
                  disabled={decide.isPending}
                  onClick={() => decide.mutate({ id: l.id, agrees: false })}
                >
                  Wrong
                </Button>
              )}
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}
