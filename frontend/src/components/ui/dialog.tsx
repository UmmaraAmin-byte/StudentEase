import * as Radix from '@radix-ui/react-dialog'
import { X } from 'lucide-react'
import type { ReactNode } from 'react'

import { ApiError } from '../../lib/api'
import { Button } from './button'
import { FormError } from './states'

type Props = {
  open: boolean
  onClose: () => void
  title: string
  description?: string
  children: ReactNode
}

export function Dialog({ open, onClose, title, description, children }: Props) {
  return (
    <Radix.Root open={open} onOpenChange={(next) => !next && onClose()}>
      <Radix.Portal>
        <Radix.Overlay className="fixed inset-0 bg-ink/50" />
        <Radix.Content
          aria-describedby={description ? undefined : ''}
          className="fixed top-1/2 left-1/2 max-h-[92dvh] w-[calc(100%-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-2xl bg-surface p-6 shadow-xl"
        >
          <div className="mb-5 flex items-start justify-between gap-4">
            <div>
              <Radix.Title className="text-2xl font-bold">{title}</Radix.Title>
              {description && (
                <Radix.Description className="mt-1 text-muted">{description}</Radix.Description>
              )}
            </div>
            <Radix.Close aria-label="Close" className="-m-2 grid size-11 shrink-0 place-items-center">
              <X aria-hidden className="size-5" />
            </Radix.Close>
          </div>
          {children}
        </Radix.Content>
      </Radix.Portal>
    </Radix.Root>
  )
}

type ConfirmProps = Omit<Props, 'children'> & {
  action: string
  busy: boolean
  error: Error | null
  onConfirm: () => void
}

export function ConfirmDialog({ action, busy, error, onConfirm, ...dialog }: ConfirmProps) {
  return (
    <Dialog {...dialog}>
      <FormError error={error instanceof ApiError ? error : null} />
      <div className="flex flex-wrap justify-end gap-3">
        <Button variant="secondary" onClick={dialog.onClose}>
          Keep it
        </Button>
        <Button variant="danger" busy={busy} onClick={onConfirm}>
          {action}
        </Button>
      </div>
    </Dialog>
  )
}
