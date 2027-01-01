import { FileUp } from 'lucide-react'
import { type DragEvent, useRef, useState } from 'react'

import { Button } from '../../components/ui/button'
import { SelectField } from '../../components/ui/field'
import { FormError } from '../../components/ui/states'
import type { Category } from '../../lib/api'
import { cn } from '../../lib/cn'
import { ACCEPT, categoryNames, formatSize, fromDrop, fromInput, type PickedFile, sizeProblem } from './files'
import { useUpload } from './queries'

/** The Android app in android/ cannot hand over a whole folder, and nothing can be dropped there. */
const inApp = navigator.userAgent.includes('ExamReadyApp')

export function UploadPanel({ courseId }: { courseId: string }) {
  const [files, setFiles] = useState<PickedFile[]>([])
  const [category, setCategory] = useState<Category | ''>('')
  const [over, setOver] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)
  const folderInput = useRef<HTMLInputElement>(null)
  const upload = useUpload(courseId, () => setFiles([]))
  const problem = sizeProblem(files)

  function pick(picked: PickedFile[]) {
    upload.reset()
    setFiles(picked)
  }

  async function drop(event: DragEvent) {
    event.preventDefault()
    setOver(false)
    if (!upload.isPending) pick(await fromDrop(event.dataTransfer.items))
  }

  return (
    <div
      onDragOver={(event) => {
        event.preventDefault()
        setOver(true)
      }}
      onDragLeave={() => setOver(false)}
      onDrop={drop}
      className={cn(
        'rounded-2xl border-2 border-dashed border-field bg-surface p-6',
        over && 'border-brand bg-brand/5',
      )}
    >
      <FormError error={upload.error} />
      <input
        ref={fileInput}
        type="file"
        multiple
        hidden
        accept={ACCEPT}
        aria-label="Files to upload"
        onChange={(event) => {
          pick(fromInput(event.target.files))
          event.target.value = ''
        }}
      />
      <input
        ref={(node) => {
          folderInput.current = node
          node?.setAttribute('webkitdirectory', '')
        }}
        type="file"
        multiple
        hidden
        aria-label="Folder to upload"
        onChange={(event) => {
          pick(fromInput(event.target.files))
          event.target.value = ''
        }}
      />
      {files.length === 0 ? (
        <div className="flex flex-wrap items-center gap-x-6 gap-y-4">
          <FileUp aria-hidden className="size-8 text-brand" />
          <div className="min-w-56 flex-1">
            <p className="font-semibold">{inApp ? 'Add files or a ZIP' : 'Drop files, a folder or a ZIP here'}</p>
            <p className="text-sm text-muted">
              PDF, Word, PowerPoint, Excel, CSV, text, PNG or JPEG. Up to 50 MB each.
            </p>
          </div>
          <div className="flex flex-wrap gap-3">
            <Button onClick={() => fileInput.current?.click()}>Choose files</Button>
            {!inApp && (
              <Button variant="secondary" onClick={() => folderInput.current?.click()}>
                Choose folder
              </Button>
            )}
          </div>
        </div>
      ) : (
        <div className="space-y-5">
          <p className="font-semibold wrap-anywhere">
            {files.length === 1 ? files[0].file.name : `${files.length} files`}{' '}
            <span className="font-normal text-muted">
              ({formatSize(files.reduce((sum, { file }) => sum + file.size, 0))})
            </span>
          </p>
          {problem && <FormError error={new Error(problem)} />}
          <div className="max-w-sm">
            <SelectField
              label="Type of material"
              hint="Choose “Handwritten notes” for handwriting, so it is read the right way."
              value={category}
              onChange={(event) => setCategory(event.target.value as Category | '')}
            >
              <option value="">Guess from file names</option>
              {Object.entries(categoryNames).map(([value, name]) => (
                <option key={value} value={value}>
                  {name}
                </option>
              ))}
            </SelectField>
          </div>
          <div className="flex flex-wrap gap-3">
            <Button
              busy={upload.isPending}
              disabled={problem !== null}
              onClick={() => upload.mutate({ files, category })}
            >
              {upload.isPending ? 'Uploading…' : 'Upload'}
            </Button>
            <Button variant="quiet" disabled={upload.isPending} onClick={() => pick([])}>
              Cancel
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}
