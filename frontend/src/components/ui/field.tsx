import { type ComponentProps, type ReactNode, useId } from 'react'

import { cn } from '../../lib/cn'

const control =
  'min-h-11 w-full rounded-lg border border-field bg-surface px-3 text-base aria-invalid:border-danger aria-invalid:border-2'

type Shared = { label: string; hint?: string; error?: string }

function Frame(props: Shared & { id: string; children: ReactNode }) {
  return (
    <div>
      <label htmlFor={props.id} className="mb-1.5 block font-semibold">
        {props.label}
      </label>
      {props.children}
      {props.hint && (
        <p id={`${props.id}-hint`} className="mt-1.5 text-sm text-muted">
          {props.hint}
        </p>
      )}
      {props.error && (
        <p id={`${props.id}-error`} className="mt-1.5 text-sm font-medium text-danger">
          {props.error}
        </p>
      )}
    </div>
  )
}

function describe(id: string, { hint, error }: Shared) {
  return {
    'aria-invalid': error ? true : undefined,
    'aria-describedby': cn(hint && `${id}-hint`, error && `${id}-error`) || undefined,
  }
}

export function TextField({ label, hint, error, className, ...props }: Shared & ComponentProps<'input'>) {
  const id = useId()
  const shared = { label, hint, error }
  return (
    <Frame id={id} {...shared}>
      <input id={id} className={cn(control, className)} {...describe(id, shared)} {...props} />
    </Frame>
  )
}

export function SelectField({ label, hint, error, className, ...props }: Shared & ComponentProps<'select'>) {
  const id = useId()
  const shared = { label, hint, error }
  return (
    <Frame id={id} {...shared}>
      <select id={id} className={cn(control, className)} {...describe(id, shared)} {...props} />
    </Frame>
  )
}

export function TextArea({ label, hint, error, className, ...props }: Shared & ComponentProps<'textarea'>) {
  const id = useId()
  const shared = { label, hint, error }
  return (
    <Frame id={id} {...shared}>
      <textarea id={id} rows={3} className={cn(control, 'py-2', className)} {...describe(id, shared)} {...props} />
    </Frame>
  )
}
