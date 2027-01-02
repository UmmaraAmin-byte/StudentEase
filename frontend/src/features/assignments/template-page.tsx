import type { FormEvent } from 'react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'

import { Button } from '../../components/ui/button'
import { ConfirmDialog } from '../../components/ui/dialog'
import { SelectField, TextArea, TextField } from '../../components/ui/field'
import { FormError, LoadError, Loading } from '../../components/ui/states'
import type { TemplateDetail } from '../../lib/api'
import { formText } from '../../lib/form'
import { factNames, lasting, QUESTIONS } from './names'
import { useChangeTemplate, useDeleteTemplate, useOpenSample, useTemplate } from './queries'

const PLACE = '(questions)'

export function TemplatePage() {
  const { courseId = '', templateId = '' } = useParams()
  const template = useTemplate(templateId)
  if (template.error) return <LoadError error={template.error} onRetry={() => template.refetch()} />
  if (!template.data) return <Loading label="Reading your template…" />
  return <Review key={templateId} courseId={courseId} template={template.data} />
}

function Review({ courseId, template }: { courseId: string; template: TemplateDetail }) {
  const navigate = useNavigate()
  const back = `/courses/${courseId}/assignments`
  const details = useChangeTemplate()
  const cover = useChangeTemplate()
  const sample = useOpenSample(template.id)
  const [deleting, setDeleting] = useState(false)
  const remove = useDeleteTemplate(() => navigate(back, { replace: true }))
  const [wrong, setWrong] = useState(false)

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const sections = formText(form, 'sections')
      .split('\n')
      .map((s) => s.trim())
      .filter(Boolean)
      .map((s) => (s.toLowerCase() === PLACE ? QUESTIONS : s))
    const unclear = sections.filter((s) => s === QUESTIONS).length !== 1
    setWrong(unclear)
    if (unclear) return
    details.mutate({
      id: template.id,
      body: {
        name: formText(form, 'template_name'),
        details: Object.fromEntries(lasting.map((key) => [key, formText(form, key)])),
        sections,
        with_questions: form.has('with_questions'),
        with_references: form.has('with_references'),
      },
    })
  }

  const choose = (line: string, choice: string) => {
    const { [line]: _, ...others } = template.choices
    cover.mutate({ id: template.id, body: { choices: choice ? { ...others, [line]: choice } : others } })
  }

  return (
    <>
      <Link to={back} className="font-semibold text-brand underline">
        Back to assignments
      </Link>
      <h1 className="mt-3 text-4xl font-extrabold tracking-tight wrap-anywhere">{template.name}</h1>
      <p className="mt-2 max-w-prose">
        Check this once. After that, every new assignment is written into a copy of this file. Your name and
        number are filled in here and are not sent to the AI.
      </p>
      <div className="mt-5 flex flex-wrap gap-3">
        <Button busy={sample.isPending} onClick={() => sample.mutate('pdf')}>
          {sample.isPending ? 'Making the sample…' : 'See a sample'}
        </Button>
        {!template.in_use && (
          <Button
            variant="secondary"
            busy={cover.isPending}
            onClick={() => cover.mutate({ id: template.id, body: { use: true } })}
          >
            Use for new assignments
          </Button>
        )}
        <Button variant="quiet" className="text-danger" onClick={() => setDeleting(true)}>
          Delete template
        </Button>
      </div>
      <div className="mt-4">
        <FormError error={sample.error} />
      </div>

      <div className="mt-6 grid items-start gap-8 lg:grid-cols-2">
        <form onSubmit={save} className="space-y-5 rounded-2xl border border-line bg-surface p-6">
          <h2 className="text-2xl font-bold">The same every time</h2>
          <FormError
            error={wrong ? new Error(`Keep one line with ${PLACE}, where the questions go.`) : details.error}
          />
          <div className="grid gap-5 sm:grid-cols-2">
            {lasting.map((key) => (
              <TextField
                key={key}
                label={factNames[key]}
                name={key}
                maxLength={200}
                defaultValue={template.details[key]}
              />
            ))}
          </div>
          <TextArea
            label="Parts of the assignment"
            name="sections"
            rows={Math.max(4, template.sections.length + 1)}
            defaultValue={template.sections.map((s) => (s === QUESTIONS ? PLACE : s)).join('\n')}
            hint={`One heading on each line. ${PLACE} is the place of your teacher’s questions.`}
          />
          <div>
            {(
              [
                ['with_questions', 'Repeat each question above its answer', template.with_questions],
                ['with_references', 'Add a list of references at the end', template.with_references],
              ] as const
            ).map(([name, label, on]) => (
              <label key={name} className="flex min-h-11 items-center gap-3">
                <input type="checkbox" name={name} defaultChecked={on} className="size-5 shrink-0 accent-brand" />
                {label}
              </label>
            ))}
          </div>
          <TextField label="Name of this template" name="template_name" maxLength={120} required defaultValue={template.name} />
          <div className="flex flex-wrap items-center gap-4">
            <Button type="submit" busy={details.isPending}>
              Save
            </Button>
            <p role="status" className="font-semibold">
              {details.isSuccess && !details.isPending && 'Saved'}
            </p>
          </div>
        </form>

        <section aria-labelledby="cover" className="rounded-2xl border border-line bg-surface p-6">
          <h2 id="cover" className="text-2xl font-bold">
            What was found on the cover
          </h2>
          <p className="mt-2 text-muted">
            At the right is what the app writes there in each new assignment. If an old title still says “Stays the same”, choose “Title of the assignment”.
          </p>
          <div className="mt-4">
            <FormError error={cover.error} />
          </div>
          {template.lines.length === 0 && <p>This file has no cover. It starts with the first answer.</p>}
          <ul className="divide-y divide-line">
            {template.lines.map((line) => (
              <li key={line.id} className="grid gap-2 py-3 sm:grid-cols-[minmax(0,1fr)_15rem] sm:items-center">
                <span className="wrap-anywhere">{line.text || '(empty)'}</span>
                <select
                  aria-label={`What is “${line.text || 'this line'}”?`}
                  value={template.choices[line.id] ?? ''}
                  disabled={cover.isPending}
                  onChange={(event) => choose(line.id, event.target.value)}
                  className="min-h-11 w-full rounded-lg border border-field bg-surface px-2"
                >
                  <option value="">
                    {line.slots.length && !template.choices[line.id]
                      ? [...new Set(line.slots.map((s) => factNames[s.key]))].join(', ')
                      : line.slots.length
                        ? 'Undo my choice'
                        : 'Stays the same'}
                  </option>
                  {(line.slots.length > 0 || template.choices[line.id] === 'keep') && (
                    <option value="keep">Keep these words</option>
                  )}
                  <option value="remove">Leave out</option>
                  {Object.entries(factNames).map(([key, name]) => (
                    <option key={key} value={key}>
                      {name}
                    </option>
                  ))}
                </select>
              </li>
            ))}
          </ul>
          {template.blocks.length > 0 && (
            <div className="mt-5 border-t border-line pt-5">
              <SelectField
                label="Where do the answers begin?"
                hint="Everything before this stays. The rest of the old file is left out."
                value={template.start}
                disabled={cover.isPending}
                onChange={(event) =>
                  cover.mutate({ id: template.id, body: { start: Number(event.target.value) } })
                }
              >
                {!template.blocks.some((b) => b.index === template.start) && (
                  <option value={template.start}>After the cover</option>
                )}
                {template.blocks.map((b) => (
                  <option key={b.index} value={b.index}>
                    At “{b.text.slice(0, 60)}”
                  </option>
                ))}
              </SelectField>
            </div>
          )}
        </section>
      </div>
      <ConfirmDialog
        open={deleting}
        onClose={() => setDeleting(false)}
        title="Delete this template?"
        description="Assignments that use it stay, and get your other template. This cannot be undone."
        action="Delete template"
        busy={remove.isPending}
        error={remove.error}
        onConfirm={() => remove.mutate(template.id)}
      />
    </>
  )
}
