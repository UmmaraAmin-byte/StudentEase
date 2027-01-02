import { Check, Circle } from 'lucide-react'
import type { FormEvent } from 'react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'

import { Passage } from '../../components/passage'
import { Button } from '../../components/ui/button'
import { ConfirmDialog, Dialog } from '../../components/ui/dialog'
import { SelectField, TextArea, TextField } from '../../components/ui/field'
import { fieldErrors, FormError, LoadError, Loading } from '../../components/ui/states'
import type { AssignmentDetail, AssignmentPart } from '../../lib/api'
import { daysUntil, formatDay } from '../../lib/dates'
import { formOptional, formText } from '../../lib/form'
import { plural } from '../tests/names'
import { AnswerText } from './answer-text'
import { due } from './names'
import {
  useAssignment,
  useChangeAssignment,
  useDeleteAssignment,
  useOpenFile,
  useRetryDraft,
  useSavePart,
  useTemplates,
  useUndo,
  useWriteAgain,
} from './queries'
import { numbersIn } from './text'

export function AssignmentPage() {
  const { courseId = '', assignmentId = '' } = useParams()
  const assignment = useAssignment(assignmentId)
  if (assignment.error) return <LoadError error={assignment.error} onRetry={() => assignment.refetch()} />
  if (!assignment.data) return <Loading label="Loading the assignment…" />
  return <Editor key={assignmentId} courseId={courseId} assignment={assignment.data} />
}

function Editor({ courseId, assignment }: { courseId: string; assignment: AssignmentDetail }) {
  const navigate = useNavigate()
  const back = `/courses/${courseId}/assignments`
  const [open, setOpen] = useState<'cover' | 'delete' | null>(null)
  const remove = useDeleteAssignment(() => navigate(back, { replace: true }))
  const ready = assignment.stage === 'ready'
  const facts = [
    assignment.number && `Assignment ${assignment.number}`,
    assignment.teacher,
    assignment.due_on && `${formatDay(assignment.due_on)}, ${due(daysUntil(`${assignment.due_on}T00:00:00`)).toLowerCase()}`,
  ].filter(Boolean)

  return (
    <>
      <Link to={back} className="font-semibold text-brand underline">
        Back to assignments
      </Link>
      <h1 className="mt-3 max-w-3xl text-4xl font-extrabold tracking-tight wrap-anywhere">
        {assignment.title || 'New assignment'}
      </h1>
      <p className="mt-2 text-muted wrap-anywhere">{facts.join(' · ')}</p>

      {!ready && <Progress assignment={assignment} />}
      {ready && assignment.note && <p className="mt-6 font-semibold">{assignment.note}</p>}

      <div className={ready ? 'mt-8 grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_22rem]' : 'mt-8'}>
        {ready && (
          <aside className="space-y-6 lg:sticky lg:top-6 lg:order-last">
            <Finish assignment={assignment} courseId={courseId} onCover={() => setOpen('cover')} />
          </aside>
        )}
        <div className="min-w-0 space-y-6">
          {assignment.parts.map((part) => (
            <PartCard key={part.id} courseId={courseId} assignment={assignment} part={part} />
          ))}
          <details className="rounded-2xl border border-line bg-surface p-5">
            <summary className="cursor-pointer font-semibold">What your teacher asked</summary>
            <p className="mt-3 max-w-prose whitespace-pre-wrap wrap-anywhere">{assignment.brief}</p>
          </details>
          <Button variant="quiet" className="-ml-4 text-danger" onClick={() => setOpen('delete')}>
            Delete assignment
          </Button>
        </div>
      </div>

      <Dialog open={open === 'cover'} onClose={() => setOpen(null)} title="On the cover">
        <CoverForm assignment={assignment} courseId={courseId} onSaved={() => setOpen(null)} />
      </Dialog>
      <ConfirmDialog
        open={open === 'delete'}
        onClose={() => setOpen(null)}
        title="Delete this assignment?"
        description="Its questions and your answers will be deleted. This cannot be undone."
        action="Delete assignment"
        busy={remove.isPending}
        error={remove.error}
        onConfirm={() => remove.mutate(assignment.id)}
      />
    </>
  )
}

function Progress({ assignment }: { assignment: AssignmentDetail }) {
  const retry = useRetryDraft(assignment.id)
  const done = assignment.parts.filter((p) => p.drafted).length
  if (assignment.stage === 'failed')
    return (
      <div role="alert" className="mt-8 rounded-2xl border border-line bg-surface p-6">
        <p className="font-semibold">{assignment.note}</p>
        {done > 0 && <p className="mt-1">{plural(done, 'answer')} of {assignment.parts.length} are saved.</p>}
        <FormError error={retry.error} />
        <Button className="mt-4" busy={retry.isPending} onClick={() => retry.mutate()}>
          Go on with the draft
        </Button>
      </div>
    )
  return (
    <p role="status" className="mt-8 rounded-2xl border border-line bg-surface p-6 font-semibold">
      {assignment.parts.length
        ? `Writing from your documents: ${done} of ${assignment.parts.length} parts are done…`
        : 'Reading the questions…'}
    </p>
  )
}

function Finish({
  assignment,
  courseId,
  onCover,
}: {
  assignment: AssignmentDetail
  courseId: string
  onCover: () => void
}) {
  const file = useOpenFile(assignment.id)
  const change = useChangeAssignment(assignment.id)
  const general = assignment.checks.filter((c) => !c.part_id)
  const open = assignment.parts
    .map((part) => ({ part, checks: assignment.checks.filter((c) => c.part_id === part.id) }))
    .filter(({ checks }) => checks.length)
  return (
    <section aria-labelledby="finish" className="rounded-2xl border border-line bg-surface p-6">
      <h2 id="finish" className="text-2xl font-bold">
        Before you hand it in
      </h2>
      {assignment.checks.length === 0 ? (
        <p className="mt-3 flex items-center gap-2 font-semibold">
          <Check aria-hidden className="size-5 text-brand" /> Nothing is left to do.
        </p>
      ) : (
        <ul className="mt-3 max-h-[32rem] space-y-3 overflow-y-auto" tabIndex={0} aria-label="Left to do">
          {general.map((c) => (
            <li key={c.kind} className="flex gap-2.5">
              <Circle aria-hidden className="mt-1 size-4 shrink-0 text-field" />
              <span className="wrap-anywhere">{c.text}</span>
            </li>
          ))}
          {open.map(({ part, checks }) => (
            <li key={part.id} className="flex gap-2.5">
              <Circle aria-hidden className="mt-1 size-4 shrink-0 text-field" />
              <div className="min-w-0 wrap-anywhere">
                <a href={`#part-${part.id}`} className="font-semibold text-brand underline">
                  {part.heading}
                </a>
                {checks.map((c) => (
                  <p key={c.kind} className="text-sm">
                    {c.text}
                  </p>
                ))}
              </div>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-5 border-t border-line pt-5">
        <p className="text-sm text-muted wrap-anywhere">
          In your template{' '}
          <Link
            to={`/courses/${courseId}/templates/${assignment.template_id}`}
            className="font-semibold text-brand underline"
          >
            {assignment.template}
          </Link>
        </p>
        <div className="mt-3">
          <FormError error={file.error ?? change.error} />
        </div>
        <div className="flex flex-wrap gap-3">
          <Button busy={file.isPending} onClick={() => file.mutate('docx')}>
            Download Word
          </Button>
          <Button variant="secondary" busy={file.isPending} onClick={() => file.mutate('pdf')}>
            {file.isPending && file.variables === 'pdf' ? 'Making the PDF…' : 'Open PDF'}
          </Button>
        </div>
        <div className="mt-2 -ml-4 flex flex-wrap">
          <Button variant="quiet" onClick={onCover}>
            Change the cover
          </Button>
          <Button
            variant="quiet"
            busy={change.isPending}
            onClick={() => change.mutate({ handed_in: !assignment.handed_in_at })}
          >
            {assignment.handed_in_at ? 'Not handed in yet' : 'I handed it in'}
          </Button>
        </div>
      </div>
    </section>
  )
}

function CoverForm({
  assignment,
  courseId,
  onSaved,
}: {
  assignment: AssignmentDetail
  courseId: string
  onSaved: () => void
}) {
  const change = useChangeAssignment(assignment.id)
  const templates = useTemplates()
  const errors = fieldErrors(change.error)
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    change.mutate(
      {
        title: formText(form, 'title'),
        number: formText(form, 'number'),
        teacher: formText(form, 'teacher'),
        due_on: formOptional(form, 'due_on'),
        ...(form.has('template_id') && { template_id: formText(form, 'template_id') }),
      },
      { onSuccess: onSaved },
    )
  }
  return (
    <form onSubmit={submit} className="space-y-5">
      <FormError error={change.error} />
      <TextField label="Title" name="title" maxLength={200} required defaultValue={assignment.title} error={errors.title} />
      <TextField label="Assignment number" name="number" maxLength={20} defaultValue={assignment.number} />
      <TextField label="Teacher" name="teacher" maxLength={120} defaultValue={assignment.teacher} />
      <TextField
        label="Due date"
        name="due_on"
        type="date"
        defaultValue={assignment.due_on ?? ''}
        hint="This date is on the cover. Without one, it is the day of the download."
      />
      {templates.data && templates.data.length > 1 && (
        <SelectField label="Template" name="template_id" defaultValue={assignment.template_id}>
          {templates.data.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </SelectField>
      )}
      <p>
        <Link
          to={`/courses/${courseId}/templates/${assignment.template_id}`}
          className="font-semibold text-brand underline"
        >
          Your name, number and section are in the template
        </Link>
      </p>
      <Button type="submit" busy={change.isPending}>
        Save
      </Button>
    </form>
  )
}

const wishes = ['Make it shorter', 'Use simpler words', 'Add more detail', 'Add an example']

function PartCard({
  courseId,
  assignment,
  part,
}: {
  courseId: string
  assignment: AssignmentDetail
  part: AssignmentPart
}) {
  const save = useSavePart(assignment.id, part.id)
  const again = useWriteAgain(assignment.id, part.id)
  const undo = useUndo(assignment.id, part.id)
  const [editing, setEditing] = useState<string | null>(null)
  const [asking, setAsking] = useState(false)
  const used = numbersIn(part.text)
  const sources = assignment.sources.filter((s) => used.includes(s.number))
  const busy = save.isPending || again.isPending || undo.isPending
  const ready = assignment.stage === 'ready'

  const write = (wish: string) => again.mutate(wish, { onSuccess: () => setAsking(false) })

  return (
    <section
      id={`part-${part.id}`}
      aria-labelledby={`title-${part.id}`}
      className="scroll-mt-4 rounded-2xl border border-line bg-surface p-5 sm:p-6"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-4">
        <h2 id={`title-${part.id}`} className="text-2xl font-bold wrap-anywhere">
          {part.heading}
        </h2>
        {part.marks != null && <p className="text-sm text-muted">{plural(part.marks, 'mark')}</p>}
      </div>
      {part.question && (
        <p className="mt-2 max-w-prose font-semibold whitespace-pre-wrap wrap-anywhere">{part.question}</p>
      )}
      <div className="mt-4">
        <FormError error={save.error ?? again.error ?? undo.error} />
        {editing !== null ? (
          <div className="space-y-4">
            <TextArea
              label="Your answer"
              rows={Math.min(24, Math.max(8, editing.split('\n').length + 4))}
              maxLength={60000}
              value={editing}
              onChange={(event) => setEditing(event.target.value)}
              hint="Numbers such as [1] are your sources. Start a line with - for a list, and put code between two lines of ```."
            />
            <div className="flex flex-wrap gap-3">
              <Button
                busy={save.isPending}
                onClick={() => save.mutate(editing, { onSuccess: () => setEditing(null) })}
              >
                Save
              </Button>
              <Button variant="quiet" disabled={save.isPending} onClick={() => setEditing(null)}>
                Cancel
              </Button>
            </div>
          </div>
        ) : part.text ? (
          <AnswerText
            text={part.text}
            known={assignment.sources.map((s) => s.number)}
            mark={Boolean(part.question)}
          />
        ) : (
          <p className="text-muted">{ready ? 'Nothing is written yet.' : 'Not written yet'}</p>
        )}
      </div>

      {ready && editing === null && (
        <div className="mt-4 -ml-4 flex flex-wrap">
          <Button variant="quiet" disabled={busy} onClick={() => setEditing(part.text)}>
            Edit
            <span className="sr-only"> {part.heading}</span>
          </Button>
          <Button variant="quiet" disabled={busy} aria-expanded={asking} onClick={() => setAsking(!asking)}>
            Ask the AI to change it
          </Button>
          {part.can_undo && (
            <Button variant="quiet" busy={undo.isPending} disabled={busy} onClick={() => undo.mutate()}>
              Bring back my earlier text
            </Button>
          )}
        </div>
      )}
      {asking && editing === null && (
        <form
          className="mt-2 space-y-3 rounded-lg bg-page p-4"
          onSubmit={(event) => {
            event.preventDefault()
            write(formText(new FormData(event.currentTarget), 'wish'))
          }}
        >
          <div className="flex flex-wrap gap-2">
            {wishes.map((wish) => (
              <Button key={wish} variant="secondary" disabled={busy} onClick={() => write(wish)}>
                {wish}
              </Button>
            ))}
          </div>
          <TextField label="Or say what to change" name="wish" maxLength={300} required disabled={busy} />
          <Button type="submit" busy={again.isPending}>
            {again.isPending ? 'Writing…' : 'Change it'}
          </Button>
        </form>
      )}

      {sources.length > 0 && (
        <details className="mt-4 border-t border-line pt-4">
          <summary className="cursor-pointer font-semibold">
            {plural(sources.length, 'source')} in your documents
          </summary>
          {sources.map((s) => (
            <Passage key={s.number} courseId={courseId} passage={s} title={`[${s.number}]`} />
          ))}
        </details>
      )}
      {part.viva.length > 0 && (
        <details className="mt-4 border-t border-line pt-4">
          <summary className="cursor-pointer font-semibold">What your teacher may ask you about this</summary>
          <dl className="mt-3 max-w-prose space-y-3">
            {part.viva.map((v) => (
              <div key={v.question}>
                <dt className="font-semibold wrap-anywhere">{v.question}</dt>
                <dd className="wrap-anywhere">{v.answer}</dd>
              </div>
            ))}
          </dl>
        </details>
      )}
    </section>
  )
}
