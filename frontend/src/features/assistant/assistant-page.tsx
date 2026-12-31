import type { FormEvent } from 'react'
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'

import { NeedsAi } from '../../components/ai-notice'
import { Passage } from '../../components/passage'
import { Button } from '../../components/ui/button'
import { ConfirmDialog } from '../../components/ui/dialog'
import { SelectField, TextArea } from '../../components/ui/field'
import { FormError, LoadError, Loading } from '../../components/ui/states'
import type { Depth, Message } from '../../lib/api'
import { cn } from '../../lib/cn'
import { useCourse } from '../courses/queries'
import { useTopicMap } from '../topics/queries'
import { useAsk, useConversations, useDeleteConversation, useMessages, useSetDepth } from './queries'

const depths: Record<Depth, string> = {
  simple: 'Simple, for a beginner',
  standard: 'At the level of the course',
  advanced: 'In depth',
}

export function AssistantPage() {
  const { courseId = '', conversationId } = useParams()
  const [search] = useSearchParams()
  const navigate = useNavigate()
  const base = `/courses/${courseId}/assistant`
  const course = useCourse(courseId)
  const conversations = useConversations(courseId)
  const map = useTopicMap(courseId)
  const messages = useMessages(conversationId)
  const ask = useAsk(courseId, (id) => navigate(`${base}/${id}`, { replace: true }))
  const setDepth = useSetDepth()
  const [deleting, setDeleting] = useState(false)
  const remove = useDeleteConversation(() => {
    setDeleting(false)
    navigate(base, { replace: true })
  })
  const [text, setText] = useState('')
  const [newDepth, setNewDepth] = useState<Depth>('standard')
  const end = useRef<HTMLDivElement>(null)

  const count = messages.data?.length ?? 0
  useEffect(() => {
    if (count > 2 || ask.isPending) end.current?.scrollIntoView({ block: 'end' })
  }, [count, ask.isPending])

  const error = course.error ?? conversations.error ?? messages.error
  if (error)
    return (
      <LoadError
        error={error}
        onRetry={() => [course, conversations, messages].forEach((q) => q.error && q.refetch())}
      />
    )
  if (!course.data || !conversations.data || (conversationId && !messages.data))
    return <Loading label="Loading the assistant…" />

  const conversation = conversations.data.find((c) => c.id === conversationId)
  const topicId = conversation?.topic_id ?? (conversationId ? null : search.get('topic'))
  const topic = map.data?.topics.find((t) => t.id === topicId)
  const depth = conversation?.depth ?? newDepth

  function submit(event?: FormEvent) {
    event?.preventDefault()
    if (!text.trim() || ask.isPending) return
    ask.mutate(
      { conversation, topicId, depth, text: text.trim() },
      { onSuccess: () => setText('') },
    )
  }

  return (
    <>
      <Link to={`/courses/${courseId}`} className="font-semibold text-brand underline wrap-anywhere">
        Back to {course.data.title}
      </Link>
      <h1 className="mt-3 text-4xl font-extrabold tracking-tight">Ask a question</h1>
      <div className="mt-6 grid gap-8 lg:grid-cols-[16rem_minmax(0,1fr)]">
        <aside>
          <Button variant="secondary" className="w-full" onClick={() => navigate(base)}>
            New conversation
          </Button>
          {conversations.data.length > 0 && (
            <nav aria-label="Conversations" className="mt-3 max-h-48 overflow-y-auto lg:max-h-[60dvh]">
              <ul>
                {conversations.data.map((c) => (
                  <li key={c.id}>
                    <Link
                      to={`${base}/${c.id}`}
                      aria-current={c.id === conversationId ? 'page' : undefined}
                      className={cn(
                        'block min-h-11 rounded-lg px-3 py-2.5 wrap-anywhere hover:bg-surface',
                        c.id === conversationId && 'bg-surface font-semibold',
                      )}
                    >
                      {c.title}
                    </Link>
                  </li>
                ))}
              </ul>
            </nav>
          )}
        </aside>

        <div className="min-w-0">
          {topic && <p className="mb-4 font-semibold">About {topic.name}</p>}
          {!conversationId && (
            <p className="mb-4 max-w-prose">
              Answers come from the documents of this course, with a link to the page. If your
              documents do not say, the assistant tells you.
            </p>
          )}
          <ol aria-live="polite" className="space-y-6">
            {messages.data?.map((m) => (
              <li key={m.id}>
                {m.speaker === 'student' ? <Asked text={m.paragraphs[0].text} /> : <Answer courseId={courseId} message={m} />}
              </li>
            ))}
            {ask.isPending && (
              <li>
                <Asked text={ask.variables.text} />
                <p role="status" className="mt-6 text-muted">
                  Looking in your documents…
                </p>
              </li>
            )}
          </ol>

          <NeedsAi what="the assistant">
            <form onSubmit={submit} className="mt-8 space-y-4">
              <FormError error={ask.error ?? setDepth.error} />
              <TextArea
                label="Your question"
                required
                maxLength={2000}
                value={ask.isPending ? '' : text}
                disabled={ask.isPending}
                hint="You can ask for an explanation, an example, the steps, or a comparison."
                onChange={(event) => setText(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                    event.preventDefault()
                    submit()
                  }
                }}
              />
              <div className="flex flex-wrap items-end justify-between gap-4">
                <SelectField
                  label="Explain it"
                  value={depth}
                  disabled={setDepth.isPending}
                  onChange={(event) => {
                    const chosen = event.target.value as Depth
                    if (conversation) setDepth.mutate({ id: conversation.id, depth: chosen })
                    else setNewDepth(chosen)
                  }}
                >
                  {Object.entries(depths).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </SelectField>
                <div className="flex gap-3">
                  {conversation && (
                    <Button variant="quiet" className="text-danger" onClick={() => setDeleting(true)}>
                      Delete conversation
                    </Button>
                  )}
                  <Button type="submit" busy={ask.isPending}>
                    Ask
                  </Button>
                </div>
              </div>
            </form>
          </NeedsAi>
          <div ref={end} />
        </div>
      </div>
      <ConfirmDialog
        open={deleting}
        onClose={() => setDeleting(false)}
        title="Delete this conversation?"
        description="Its questions and answers will be deleted. This cannot be undone."
        action="Delete conversation"
        busy={remove.isPending}
        error={remove.error}
        onConfirm={() => conversationId && remove.mutate(conversationId)}
      />
    </>
  )
}

function Asked({ text }: { text: string }) {
  return (
    <p className="ml-auto w-fit max-w-[85%] rounded-2xl bg-brand px-4 py-3 whitespace-pre-wrap text-white wrap-anywhere">
      <span className="sr-only">You asked: </span>
      {text}
    </p>
  )
}

function Answer({ courseId, message }: { courseId: string; message: Message }) {
  return (
    <div className="space-y-4">
      {message.paragraphs.length === 0 ? (
        <p className="font-semibold">Your documents do not answer this question.</p>
      ) : (
        <div className="space-y-5 rounded-2xl border border-line bg-surface p-5">
          <h2 className="text-sm font-semibold text-muted">From your documents</h2>
          {message.paragraphs.map((p, i) => (
            <div key={i}>
              <p className="max-w-prose whitespace-pre-wrap wrap-anywhere">{p.text}</p>
              {p.sources.map((s, n) => (
                <Passage key={n} courseId={courseId} passage={s} />
              ))}
              {p.sources.length === 0 && (
                <p className="mt-1 text-sm text-muted">The document behind this was changed or deleted.</p>
              )}
            </div>
          ))}
        </div>
      )}
      {message.general && (
        <div className="rounded-2xl border border-dashed border-field p-5">
          <h2 className="text-sm font-semibold text-muted">General knowledge, not from your documents</h2>
          <p className="mt-2 max-w-prose whitespace-pre-wrap wrap-anywhere">{message.general}</p>
        </div>
      )}
    </div>
  )
}
