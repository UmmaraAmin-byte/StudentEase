import { useId } from 'react'

import type { Question } from '../../lib/api'
import { cn } from '../../lib/cn'
import { plural } from './names'

type Props = {
  question: Question
  value: string
  onChange: (text: string) => void
  onLeave?: () => void
  disabled?: boolean
}

const rows = { short: 4, scenario: 8, programming: 12, long: 14, project: 24 } as const

/** One question with the right input for its type. */
export function QuestionField({ question: q, value, onChange, onLeave, disabled }: Props) {
  const id = useId()
  const code = q.type === 'programming' || q.type === 'project'
  const options =
    q.type === 'mcq'
      ? q.options.map((text, i) => [String(i), text])
      : q.type === 'true_false'
        ? [
            ['true', 'True'],
            ['false', 'False'],
          ]
        : null
  const heading = (
    <span id={`${id}-text`} className="block text-lg font-semibold whitespace-pre-wrap wrap-anywhere">
      {q.position}. {q.body}
    </span>
  )
  const about = (
    <p className="mt-1 text-sm text-muted">
      {q.topic} · {plural(q.max_marks, 'mark')}
    </p>
  )
  if (options)
    return (
      <fieldset disabled={disabled}>
        <legend>{heading}</legend>
        {about}
        <div className="mt-3 space-y-2">
          {options.map(([key, text]) => (
            <label
              key={key}
              className={cn(
                'flex min-h-11 items-start gap-3 rounded-lg border border-line px-3 py-2.5',
                value === key ? 'border-brand bg-brand/5' : 'hover:bg-page',
              )}
            >
              <input
                type="radio"
                name={id}
                className="mt-0.5 size-5 shrink-0 accent-brand"
                checked={value === key}
                onChange={() => onChange(key)}
              />
              <span className="wrap-anywhere">{text}</span>
            </label>
          ))}
        </div>
      </fieldset>
    )
  const field = {
    'aria-labelledby': `${id}-text`,
    value,
    disabled,
    onChange: (e: { target: { value: string } }) => onChange(e.target.value),
    onBlur: onLeave,
    maxLength: 20_000,
    className: cn(
      'mt-3 min-h-11 w-full rounded-lg border border-field bg-surface px-3 py-2 text-base',
      code && 'font-mono text-sm',
    ),
  }
  return (
    <div>
      {heading}
      {about}
      {q.type === 'blank' ? (
        <input {...field} autoComplete="off" />
      ) : (
        <textarea {...field} rows={rows[q.type as keyof typeof rows]} spellCheck={!code} />
      )}
    </div>
  )
}
