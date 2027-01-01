import { Search } from 'lucide-react'
import { type FormEvent, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router'

import { Button } from '../../components/ui/button'
import { ConfirmDialog } from '../../components/ui/dialog'
import { FormError, LoadError, Loading } from '../../components/ui/states'
import type { Category, Material } from '../../lib/api'
import { cn } from '../../lib/cn'
import { formText } from '../../lib/form'
import { ACCEPT, byFolder, categoryNames, formatSize } from './files'
import {
  useDeleteMaterial,
  useMaterials,
  useReplace,
  useRetry,
  useSearch,
  useSetCategory,
} from './queries'
import { UploadPanel } from './upload-panel'

export function CourseMaterials({ courseId }: { courseId: string }) {
  const materials = useMaterials(courseId)
  const [params, setParams] = useSearchParams()
  const question = params.get('q') ?? ''
  const items = materials.data?.pages.flatMap((p) => p.items) ?? []
  const unread = materials.data?.pages[0].unread ?? 0
  const archives = materials.data?.pages[0].archives ?? []

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const q = formText(new FormData(event.currentTarget), 'q')
    setParams(q ? { q } : {}, { replace: true })
  }

  return (
    <section className="mt-10 space-y-8" aria-labelledby="materials">
      <h2 id="materials" className="text-3xl font-bold">
        Materials
      </h2>
      {items.some((m) => m.status === 'ready') && (
        <div>
          <form onSubmit={submit} role="search" className="flex gap-3">
            <input
              key={question}
              name="q"
              type="search"
              minLength={2}
              maxLength={300}
              defaultValue={question}
              aria-label="Search this course’s documents"
              placeholder="Search this course’s documents"
              className="min-h-11 w-full min-w-0 rounded-lg border border-field bg-surface px-3"
            />
            <Button type="submit" variant="secondary" aria-label="Search">
              <Search aria-hidden className="size-5" />
            </Button>
          </form>
          {question.length >= 2 && (
            <Results courseId={courseId} question={question} onClose={() => setParams({}, { replace: true })} />
          )}
        </div>
      )}
      <UploadPanel courseId={courseId} />
      {archives.map((a) => (
        <p key={a.id} role="status" className="wrap-anywhere">
          <span className="font-semibold">{a.name}</span>{' '}
          {a.error ? <span className="text-danger">{a.error}</span> : 'is being unpacked…'}
        </p>
      ))}
      {unread > 0 && (
        <p role="status">
          {unread === 1 ? '1 document is' : `${unread} documents are`} still to be read, one after another.
          You can already use the ones that are ready. Scanned pages take longest.
        </p>
      )}
      {materials.error ? (
        <LoadError error={materials.error} onRetry={() => materials.refetch()} />
      ) : materials.isPending ? (
        <Loading label="Loading documents…" />
      ) : (
        byFolder(items).map(([folder, inside]) => (
          <div key={folder}>
            {folder && <h3 className="mb-2 font-sans font-semibold wrap-anywhere">{folder}</h3>}
            <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
              {inside.map((m) => (
                <Row key={m.id} material={m} courseId={courseId} />
              ))}
            </ul>
          </div>
        ))
      )}
      {materials.hasNextPage && (
        <Button variant="secondary" busy={materials.isFetchingNextPage} onClick={() => materials.fetchNextPage()}>
          Show more documents
        </Button>
      )}
    </section>
  )
}

function statusText(m: Material): string {
  switch (m.status) {
    case 'queued':
      return 'Waiting to be read'
    case 'processing':
      return m.pages_total ? `Being read, ${m.pages_read} of ${m.pages_total} pages done` : 'Being read…'
    case 'ready':
      return m.page_count === 1 ? '1 page' : `${m.page_count} pages`
    default:
      return m.error ?? 'Not read'
  }
}

function Row({ material: m, courseId }: { material: Material; courseId: string }) {
  const [deleting, setDeleting] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const replace = useReplace()
  const retry = useRetry()
  const setCategory = useSetCategory()
  const remove = useDeleteMaterial(() => setDeleting(false))
  const page = `/courses/${courseId}/materials/${m.id}`
  const bad = m.status === 'failed' || m.status === 'rejected'

  return (
    <li className="p-4">
      <FormError error={replace.error ?? retry.error ?? setCategory.error} />
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
        <div className="min-w-56 flex-1">
          <p className="font-semibold wrap-anywhere">
            {m.status === 'ready' ? (
              <Link to={page} className="text-brand underline-offset-4 hover:underline">
                {m.name}
              </Link>
            ) : (
              m.name
            )}
          </p>
          <p className={cn('text-sm text-muted', bad && 'text-danger')}>
            {statusText(m)} · {formatSize(m.size)}
            {m.pages_to_review > 0 && (
              <>
                {' · '}
                <Link to={`${page}?page=check`} className="font-semibold text-brand underline">
                  {m.pages_to_review === 1 ? '1 page to check' : `${m.pages_to_review} pages to check`}
                </Link>
              </>
            )}
          </p>
        </div>
        <select
          aria-label={`Type of ${m.name}`}
          value={m.category}
          disabled={setCategory.isPending}
          onChange={(event) => setCategory.mutate({ id: m.id, category: event.target.value as Category })}
          className="min-h-11 rounded-lg border border-field bg-surface px-2"
        >
          {Object.entries(categoryNames).map(([value, name]) => (
            <option key={value} value={value}>
              {name}
            </option>
          ))}
        </select>
        <div className="flex flex-wrap">
          {m.status === 'failed' && (
            <Button variant="quiet" busy={retry.isPending} onClick={() => retry.mutate(m.id)}>
              Try again
            </Button>
          )}
          <input
            ref={input}
            type="file"
            hidden
            accept={ACCEPT.replace(',.zip', '')}
            aria-label={`New file for ${m.name}`}
            onChange={(event) => {
              const file = event.target.files?.[0]
              if (file) replace.mutate({ id: m.id, file })
              event.target.value = ''
            }}
          />
          <Button variant="quiet" busy={replace.isPending} onClick={() => input.current?.click()}>
            Replace
          </Button>
          <Button
            variant="quiet"
            className="text-danger"
            aria-label={`Delete ${m.name}`}
            onClick={() => setDeleting(true)}
          >
            Delete
          </Button>
        </div>
      </div>
      <ConfirmDialog
        open={deleting}
        onClose={() => setDeleting(false)}
        title="Delete this document?"
        description={`“${m.name}” and everything read from it will be deleted. This cannot be undone.`}
        action="Delete document"
        busy={remove.isPending}
        error={remove.error}
        onConfirm={() => remove.mutate(m.id)}
      />
    </li>
  )
}

function Results({ courseId, question, onClose }: { courseId: string; question: string; onClose: () => void }) {
  const search = useSearch(courseId, question)
  if (search.error) return <LoadError error={search.error} onRetry={() => search.refetch()} />
  if (!search.data) return <Loading label="Searching…" />
  return (
    <div className="mt-4 rounded-2xl border border-line bg-surface p-4">
      <div className="flex items-center justify-between gap-4">
        <h3 className="text-xl font-bold">Closest passages</h3>
        <Button variant="quiet" onClick={onClose}>
          Clear search
        </Button>
      </div>
      {search.data.items.length === 0 && <p className="text-muted">These documents have no text to search.</p>}
      <ol className="divide-y divide-line">
        {search.data.items.map((hit) => (
          <li key={hit.chunk_id} className="py-4">
            <Link
              to={`/courses/${courseId}/materials/${hit.material_id}?page=${hit.page_no}`}
              className="font-semibold text-brand underline wrap-anywhere"
            >
              {hit.material_name}, {hit.page_label}
            </Link>
            {hit.needs_review && <span className="text-sm text-muted"> · not checked yet</span>}
            {hit.heading && <p className="mt-1 font-semibold wrap-anywhere">{hit.heading}</p>}
            <p className="mt-1 line-clamp-4 whitespace-pre-line wrap-anywhere">{hit.text}</p>
          </li>
        ))}
      </ol>
    </div>
  )
}
