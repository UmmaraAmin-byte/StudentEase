import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'

import { Button } from '../../components/ui/button'
import { FormError, LoadError, Loading } from '../../components/ui/states'
import { ApiError, type DocumentPage } from '../../lib/api'
import { parsePage } from './files'
import { useMaterial, useOpenOriginal, usePage, useRetry, useReviewPage } from './queries'

const methodNames: Record<DocumentPage['method'], string> = {
  text: 'Text taken from the file',
  ocr: 'Read from a picture',
  handwriting: 'Handwriting read by Gemini',
  corrected: 'Corrected by you',
}

export function MaterialPage() {
  const { courseId = '', materialId = '' } = useParams()
  const [params, setParams] = useSearchParams()
  const material = useMaterial(materialId)
  const original = useOpenOriginal()
  const retry = useRetry()

  const back = (
    <Link to={`/courses/${courseId}`} className="font-semibold text-brand underline">
      Back to the course
    </Link>
  )
  const m = material.data
  // "check" opens the first page that still needs checking.
  const wanted = params.get('page') === 'check' ? (m?.review_pages[0] ?? 1) : Number(params.get('page') ?? 1)
  const number = Math.min(Math.max(1, Math.trunc(wanted) || 1), Math.max(1, m?.page_count ?? 1))
  const page = usePage(materialId, number, m?.status === 'ready')
  const go = (n: number) => setParams({ page: String(n) }, { replace: true })

  if (material.error instanceof ApiError && [404, 422].includes(material.error.status))
    return (
      <div className="py-16 text-center">
        <h1 className="mb-4 text-3xl font-bold">This document does not exist</h1>
        {back}
      </div>
    )
  if (material.error) return <LoadError error={material.error} onRetry={() => material.refetch()} />
  if (!m) return <Loading label="Loading document…" />

  const next = m.review_pages.find((n) => n > number) ?? m.review_pages.find((n) => n !== number)
  return (
    <>
      {back}
      <div className="mt-3 flex flex-wrap items-start justify-between gap-4">
        <h1 className="max-w-3xl text-3xl font-extrabold tracking-tight wrap-anywhere">{m.name}</h1>
        <Button variant="secondary" busy={original.isPending} onClick={() => original.mutate(m.id)}>
          Open original
        </Button>
      </div>
      <FormError error={original.error ?? retry.error} />

      {m.status !== 'ready' ? (
        <p role="status" className="py-12 text-center text-muted">
          {m.error ?? 'This document is being read…'}
        </p>
      ) : (
        <>
          <nav aria-label="Pages" className="my-6 flex flex-wrap items-center gap-3">
            <Button variant="secondary" aria-label="Previous page" disabled={number === 1} onClick={() => go(number - 1)}>
              <ChevronLeft aria-hidden className="size-5" />
            </Button>
            <span>
              {number} of {m.page_count}
            </span>
            <Button
              variant="secondary"
              aria-label="Next page"
              disabled={number === m.page_count}
              onClick={() => go(number + 1)}
            >
              <ChevronRight aria-hidden className="size-5" />
            </Button>
            {next && (
              <Button variant="quiet" onClick={() => go(next)}>
                Next page to check ({m.review_pages.length})
              </Button>
            )}
          </nav>
          {page.error ? (
            <LoadError error={page.error} onRetry={() => page.refetch()} />
          ) : page.data ? (
            <PageView
              key={`${number}-${page.data.text}`}
              materialId={m.id}
              page={page.data}
              rereading={retry.isPending}
              onReread={() => retry.mutate(m.id)}
            />
          ) : (
            <Loading label="Loading page…" />
          )}
        </>
      )}
    </>
  )
}

type ViewProps = { materialId: string; page: DocumentPage; rereading: boolean; onReread: () => void }

function PageView({ materialId, page, rereading, onReread }: ViewProps) {
  const [draft, setDraft] = useState<string | null>(null)
  const review = useReviewPage(materialId, page.page_no, () => setDraft(null))
  const sure = page.method === 'ocr' || page.method === 'handwriting' ? page.confidence : null

  return (
    <div className={page.image_url ? 'grid items-start gap-6 lg:grid-cols-2' : 'max-w-3xl'}>
      {page.image_url && (
        <img
          src={page.image_url}
          alt={`${page.label} as it looks in the original`}
          className="w-full rounded-lg border border-line bg-surface lg:sticky lg:top-6"
        />
      )}
      <section aria-label="Text that was read" className="min-w-0 rounded-2xl border border-line bg-surface p-6">
        <p className="text-sm text-muted">
          {page.label} · {methodNames[page.method]}
          {sure !== null && ` · ${Math.round(sure * 100)}% sure`}
        </p>
        <FormError error={review.error} />
        {page.needs_review && draft === null && (
          <div className="mt-3 rounded-lg bg-page p-4">
            <p className="font-semibold">Compare this text with the original and fix any mistakes.</p>
            {page.unsure.length > 0 && (
              <>
                <p className="mt-2">Least certain:</p>
                <ul className="list-disc pl-5 wrap-anywhere">
                  {page.unsure.slice(0, 10).map((line, i) => (
                    <li key={i}>{line}</li>
                  ))}
                </ul>
              </>
            )}
            {page.note && <p className="mt-2">{page.note}</p>}
            <div className="mt-3 flex flex-wrap gap-3">
              <Button busy={review.isPending} onClick={() => review.mutate(undefined)}>
                Text is correct
              </Button>
              {page.note && (
                <Button variant="secondary" busy={rereading} onClick={onReread}>
                  Read again
                </Button>
              )}
            </div>
          </div>
        )}
        {draft === null ? (
          <>
            <PageText text={page.text} />
            {page.figures > 0 && page.method === 'text' && (
              <p className="mt-4 text-sm text-muted">Pictures on this page are not read as text.</p>
            )}
            <Button variant="quiet" className="mt-4 -ml-4" onClick={() => setDraft(page.text)}>
              Correct the text
            </Button>
          </>
        ) : (
          <form
            className="mt-3 space-y-3"
            onSubmit={(event) => {
              event.preventDefault()
              review.mutate(draft)
            }}
          >
            <textarea
              aria-label="Page text"
              aria-describedby="text-hint"
              value={draft}
              maxLength={50_000}
              rows={18}
              onChange={(event) => setDraft(event.target.value)}
              className="w-full rounded-lg border border-field p-3 text-base"
            />
            <p id="text-hint" className="text-sm text-muted">
              Start a line with ## to make it a heading.
            </p>
            <div className="flex flex-wrap gap-3">
              <Button type="submit" busy={review.isPending}>
                Save text
              </Button>
              <Button variant="quiet" onClick={() => setDraft(null)}>
                Cancel
              </Button>
            </div>
          </form>
        )}
      </section>
    </div>
  )
}

function PageText({ text }: { text: string }) {
  if (!text) return <p className="mt-4 text-muted">No text was found on this page.</p>
  return (
    <div className="mt-4 space-y-4 wrap-anywhere">
      {parsePage(text).map((part, i) =>
        part.kind === 'heading' ? (
          <h2 key={i} className="text-xl font-bold">
            {part.text}
          </h2>
        ) : part.kind === 'table' ? (
          <div key={i} className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-sm">
              <tbody>
                {part.rows.map((row, r) => (
                  <tr key={r} className="border-b border-line">
                    {row.map((cell, c) => {
                      const Cell = r === 0 ? 'th' : 'td'
                      return (
                        <Cell key={c} className="px-2 py-1.5 align-top">
                          {cell}
                        </Cell>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p key={i} className="whitespace-pre-line">
            {part.text}
          </p>
        ),
      )}
    </div>
  )
}
