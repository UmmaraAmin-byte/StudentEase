import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'

import { useSession } from '../../app/session'
import { Button } from '../../components/ui/button'
import { Dialog } from '../../components/ui/dialog'
import { TextField } from '../../components/ui/field'
import { fieldErrors, FormError } from '../../components/ui/states'
import { api, call } from '../../lib/api'
import { formText } from '../../lib/form'

export function Account() {
  const { signOut } = useSession()
  const [open, setOpen] = useState(false)
  const save = useMutation({
    mutationFn: async () => {
      const file = (await call(api.POST('/api/v1/me/export', { parseAs: 'blob' }))) as Blob
      const link = document.createElement('a')
      link.href = URL.createObjectURL(file)
      link.download = 'examready-export.zip'
      link.click()
      setTimeout(() => URL.revokeObjectURL(link.href), 60_000)
    },
  })
  const remove = useMutation({
    mutationFn: (password: string) => call(api.DELETE('/api/v1/me', { body: { password } })),
    onSuccess: signOut,
  })
  return (
    <section className="mt-8 max-w-xl rounded-2xl border border-line bg-surface p-6">
      <h2 className="text-2xl font-bold">Your data</h2>
      <p className="mt-2 mb-4">
        Download everything we hold about you: your records as a data file, and the documents you uploaded.
      </p>
      <FormError error={save.error} />
      <Button variant="secondary" busy={save.isPending} onClick={() => save.mutate()}>
        {save.isPending ? 'Preparing your file…' : 'Download my data'}
      </Button>
      <h3 className="mt-8 text-xl font-bold">Delete your account</h3>
      <p className="mt-2 mb-4">
        Your courses, documents, tests, plans and answers are deleted at once. Backups lose them within 30
        days.
      </p>
      <Button variant="secondary" className="text-danger" onClick={() => setOpen(true)}>
        Delete my account
      </Button>
      <Dialog
        open={open}
        onClose={() => {
          setOpen(false)
          remove.reset()
        }}
        title="Delete your account?"
        description="Everything you have in ExamReady will be deleted. This cannot be undone."
      >
        <form
          className="space-y-5"
          onSubmit={(event) => {
            event.preventDefault()
            remove.mutate(formText(new FormData(event.currentTarget), 'password'))
          }}
        >
          <FormError error={remove.error} />
          <TextField
            label="Your password"
            name="password"
            type="password"
            autoComplete="current-password"
            required
            error={fieldErrors(remove.error).password}
          />
          <Button type="submit" variant="danger" busy={remove.isPending}>
            Delete everything
          </Button>
        </form>
      </Dialog>
    </section>
  )
}
