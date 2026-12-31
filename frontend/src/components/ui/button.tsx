import type { ComponentProps } from 'react'

import { cn } from '../../lib/cn'

const styles = {
  primary: 'bg-brand text-white hover:bg-brand-dark',
  secondary: 'border border-field bg-surface hover:bg-page',
  quiet: 'text-brand hover:bg-brand/10',
  danger: 'bg-danger text-white hover:bg-danger/90',
}

export function buttonClass(variant: keyof typeof styles = 'primary', className?: string) {
  return cn(
    'inline-flex min-h-11 items-center justify-center gap-2 rounded-lg px-4 font-semibold transition-colors',
    'disabled:cursor-not-allowed disabled:opacity-60',
    styles[variant],
    className,
  )
}

type Props = ComponentProps<'button'> & { variant?: keyof typeof styles; busy?: boolean }

export function Button({ variant, busy, disabled, className, type = 'button', ...props }: Props) {
  return (
    <button
      type={type}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      className={buttonClass(variant, className)}
      {...props}
    />
  )
}
