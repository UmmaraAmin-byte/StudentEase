import type { FormEvent } from 'react'
import { useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'

import { NeedsAi } from '../../components/ai-notice'
import { Button, buttonClass } from '../../components/ui/button'
import { SelectField, TextArea, TextField } from '../../components/ui/field'
import { fieldErrors, FormError, LoadError, Loading } from '../../components/ui/states'
import type { AssignmentRow, NewAssignment, Template } from '../../lib/api'
import { daysUntil } from '../../lib/dates'
import { formOptional, formText } from '../../lib/form'
import { useCourse } from '../courses/queries'
import { useMaterials, useUpload } from '../materials/queries'
import { due } from './names'
import {
  useAddStarter,
  useAddTemplate,
  useAssignments,
  useChangeTemplate,
  useCreateAssignment,
  useNextAssignment,
  useTemplates,
} from './queries'

export function AssignmentsPage() {
  const { courseId = '' } = useParams()
  const course = useCourse(courseId)
  const assignments = useAssignments(courseId)
  const templates = useTemplates()

  const error = course.error ?? assignments.error ?? templates.error
  if (error)
    return (
      <LoadError
        error={error}
        onRetry={() => [course, assignments, templates].forEach((q) => q.error && q.refetch())}
      />
    )
  if (!course.data || !assignments.data || !templates.data) return <Loading label="Loading assignments…" />

  return (
    <>
      <Link to={`/courses/${courseId}`} className="font-semibold text-brand underline wrap-anywhere">
        Back to {course.data.title}
      </Link>
      <h1 className="mt-3 text-4xl font-extrabold tracking-tight">Assignments</h1>
      <p className="mt-2 max-w-prose">
        Give the questions, and get a first draft from your own course documents, with the page behind each
        point. You correct it and finish it. Then you download it in your own template.
      </p>

      <div className="mt-8 grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="min-w-0 space-y-10">
          {assignments.data.length > 0 && (
            <section aria-labelledby="yours">
              <h2 id="yours" className="mb-3 text-2xl font-bold">
                Your assignments
              </h2>
              <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
                {assignments.data.map((a) => (
                  <li key={a.id}>
                    <Link
                      to={`/courses/${courseId}/assignments/${a.id}`}
                      className="flex min-h-14 flex-wrap items-center gap-x-4 px-4 py-2 hover:bg-page"
                    >
                      <span className="flex-1 font-semibold wrap-anywhere">
                        {a.number && `${a.number}. `}
                        {a.title || 'New assignment'}
                      </span>
                      <span className="text-sm font-semibold">{state(a)}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          )}
          <NeedsAi what="drafting assignments">
            <NewAssignmentForm courseId={courseId} templates={templates.data} />
          </NeedsAi>
        </div>
        <Templates courseId={courseId} templates={templates.data} />
      </div>
    </>
  )
}

function state(a: AssignmentRow): string {
  if (a.stage === 'preparing') return 'Being drafted'
  if (a.stage === 'failed') return 'Draft stopped'
  if (a.handed_in_at) return 'Handed in'
  return a.due_on ? due(daysUntil(`${a.due_on}T00:00:00`)) : 'Draft ready'
}

const reading = ['queued', 'processing']

function NewAssignmentForm({ courseId, templates }: { courseId: string; templates: Template[] }) {
  const navigate = useNavigate()
  const create = useCreateAssignment(courseId, (id) => navigate(`/courses/${courseId}/assignments/${id}`))
  const next = useNextAssignment(courseId)
  const documents = useMaterials(courseId).data?.pages.flatMap((p) => p.items) ?? []
  const upload = useUpload(courseId, () => {})
  const picker = useRef<HTMLInputElement>(null)
  const [from, setFrom] = useState<'text' | 'file'>('text')
  const [chosen, setChosen] = useState('')
  const errors = fieldErrors(create.error)
  const sent = documents.find((d) => d.id === chosen)
  const usable = documents.filter((d) => d.status === 'ready')
  // The sheets of the teacher come first, and then everything else.
  const sheets = usable.filter((d) => d.category === 'assignment' || d.category === 'lab_manual')
  const others = usable.filter((d) => !sheets.includes(d))
  const busy = upload.isPending || Boolean(sent && reading.includes(sent.status))
  const refused = sent && !reading.includes(sent.status) && !['ready', 'duplicate'].includes(sent.status)

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const body: NewAssignment = {
      title: formText(form, 'title'),
      number: formText(form, 'number'),
      teacher: formText(form, 'teacher'),
      due_on: formOptional(form, 'due_on'),
      wish: formText(form, 'wish'),
      brief: from === 'text' ? formText(form, 'brief') : '',
      material_id: from === 'file' ? (sent?.duplicate_of ?? chosen) || null : null,
      template_id: formOptional(form, 'template_id'),
    }
    create.mutate(body)
  }

  if (next.error) return <LoadError error={next.error} onRetry={() => next.refetch()} />
  if (!next.data) return <Loading label="Loading the form…" />
  return (
    <form onSubmit={submit} className="max-w-2xl space-y-6 rounded-2xl border border-line bg-surface p-6">
      <h2 className="text-2xl font-bold">New assignment</h2>
      <FormError error={create.error ?? upload.error} />
      <fieldset>
        <legend className="mb-1 font-semibold">Where are the questions?</legend>
        {(
          [
            ['text', 'I paste or type them'],
            ['file', 'In a file or a photo of the sheet'],
          ] as const
        ).map(([value, label]) => (
          <label key={value} className="flex min-h-11 items-center gap-3">
            <input
              type="radio"
              name="from"
              className="size-5 shrink-0 accent-brand"
              checked={from === value}
              onChange={() => setFrom(value)}
            />
            {label}
          </label>
        ))}
      </fieldset>
      {from === 'text' ? (
        <TextArea
          label="Questions"
          name="brief"
          rows={7}
          maxLength={20000}
          required
          error={errors.brief}
          hint="Paste everything your teacher wrote, with the marks."
        />
      ) : (
        <div className="space-y-4">
          <input
            ref={picker}
            type="file"
            hidden
            accept=".pdf,.docx,.doc,.pptx,.ppt,.txt,.png,.jpg,.jpeg"
            aria-label="Assignment sheet"
            onChange={(event) => {
              const file = event.target.files?.[0]
              event.target.value = ''
              if (!file) return
              upload.mutate(
                { files: [{ file, path: file.name }], category: 'assignment' },
                { onSuccess: (batches) => setChosen(batches[0]?.files[0]?.id ?? '') },
              )
            }}
          />
          <Button variant="secondary" busy={busy} onClick={() => picker.current?.click()}>
            {upload.isPending ? 'Uploading…' : busy ? 'Reading the file…' : 'Choose a file'}
          </Button>
          <p role="status" className="text-sm wrap-anywhere">
            {sent && busy && `Reading ${sent.name}. This takes a moment.`}
            {sent && ['ready', 'duplicate'].includes(sent.status) && `${sent.name} is ready.`}
          </p>
          {refused && <FormError error={new Error(sent.error ?? 'This file could not be read.')} />}
          {usable.length > 0 && !busy && (
            <SelectField
              label="Or a document of this course"
              value={usable.some((d) => d.id === chosen) ? chosen : ''}
              error={errors.material_id ?? errors.brief}
              onChange={(event) => setChosen(event.target.value)}
            >
              <option value="">Choose…</option>
              {[...sheets, ...others].map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </SelectField>
          )}
        </div>
      )}
      <div className="grid gap-5 sm:grid-cols-2">
        <TextField
          label="Assignment number (optional)"
          name="number"
          maxLength={20}
          hint={`Left empty, it comes from the questions, or it is ${next.data.number}.`}
        />
        <TextField label="Due date (optional)" name="due_on" type="date" />
        <TextField
          label="Title (optional)"
          name="title"
          maxLength={200}
          hint="Left empty, it comes from the questions."
        />
        <TextField label="Teacher (optional)" name="teacher" maxLength={120} defaultValue={next.data.teacher} />
      </div>
      <TextField
        label="Anything to keep in mind? (optional)"
        name="wish"
        maxLength={500}
        hint="For example: use C++, or an example about a library."
      />
      {templates.length > 1 && (
        <SelectField label="Template" name="template_id" defaultValue={templates[0].id}>
          {templates.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </SelectField>
      )}
      <Button type="submit" busy={create.isPending} disabled={from === 'file' && (!chosen || busy || refused)}>
        Write a first draft
      </Button>
    </form>
  )
}

function Templates({ courseId, templates }: { courseId: string; templates: Template[] }) {
  const navigate = useNavigate()
  const open = (id: string) => navigate(`/courses/${courseId}/templates/${id}`)
  const add = useAddTemplate((t) => open(t.id))
  const starter = useAddStarter((t) => open(t.id))
  const change = useChangeTemplate()
  const picker = useRef<HTMLInputElement>(null)
  const [current, ...others] = templates
  const message = fieldErrors(add.error).file
  return (
    <section aria-labelledby="template" className="rounded-2xl border border-line bg-surface p-6">
      <h2 id="template" className="text-2xl font-bold">
        Your template
      </h2>
      <FormError error={message ? new Error(message) : (add.error ?? starter.error ?? change.error)} />
      {current ? (
        <>
          <p className="mt-3 font-semibold wrap-anywhere">{current.name}</p>
          <p className="text-muted">Every new assignment gets this cover and style, with your details filled in.</p>
          <Link
            to={`/courses/${courseId}/templates/${current.id}`}
            className={buttonClass('secondary', 'mt-4')}
          >
            Check or change it
          </Link>
        </>
      ) : (
        <p className="mt-3">
          Add your Word file once, and every assignment comes out in it. An old assignment works too: its
          cover, logo and fonts are kept, and its answers are left out.
        </p>
      )}
      <input
        ref={picker}
        type="file"
        hidden
        accept=".docx"
        aria-label="Template file"
        onChange={(event) => {
          const file = event.target.files?.[0]
          event.target.value = ''
          if (file) add.mutate(file)
        }}
      />
      <div className="mt-5 flex flex-wrap gap-3">
        <Button variant={current ? 'secondary' : 'primary'} busy={add.isPending} onClick={() => picker.current?.click()}>
          {add.isPending ? 'Reading it…' : current ? 'Add another Word file' : 'Add my Word file'}
        </Button>
      </div>
      <p className="mt-5 text-sm text-muted">{current ? 'Or add a ready-made one:' : 'No file? Start with a ready-made one:'}</p>
      <div className="-ml-4 flex flex-wrap">
        <Button variant="quiet" busy={starter.isPending} onClick={() => starter.mutate('assignment')}>
          University assignment
        </Button>
        <Button variant="quiet" busy={starter.isPending} onClick={() => starter.mutate('lab_report')}>
          Lab report
        </Button>
      </div>
      {others.length > 0 && (
        <>
          <h3 className="mt-5 font-bold">Your other templates</h3>
          <ul>
            {others.map((t) => (
              <li key={t.id} className="flex flex-wrap items-center justify-between gap-x-3">
                <Link
                  to={`/courses/${courseId}/templates/${t.id}`}
                  className="py-2 font-semibold text-brand underline wrap-anywhere"
                >
                  {t.name}
                </Link>
                <Button
                  variant="quiet"
                  aria-label={`Use ${t.name}`}
                  busy={change.isPending}
                  onClick={() => change.mutate({ id: t.id, body: { use: true } })}
                >
                  Use this one
                </Button>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}
