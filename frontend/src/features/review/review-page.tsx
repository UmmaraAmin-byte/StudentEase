import { useState } from 'react'
import { Link, useParams } from 'react-router'

import { Passage } from '../../components/passage'
import { Button, buttonClass } from '../../components/ui/button'
import { Empty, FormError, LoadError, Loading } from '../../components/ui/states'
import type { Card } from '../../lib/api'
import { cn } from '../../lib/cn'
import { useCourse } from '../courses/queries'
import { plural } from '../tests/names'
import { useDeck, useReviewCard } from './queries'
import { after, cardId, startRound } from './round'

const link = 'font-semibold text-brand underline'

export function ReviewPage() {
  const { courseId = '' } = useParams()
  const course = useCourse(courseId)
  const deck = useDeck(courseId)
  const error = course.error ?? deck.error
  if (error) return <LoadError error={error} onRetry={() => (course.error ? course : deck).refetch()} />
  if (!course.data || !deck.data) return <Loading label="Loading your cards…" />
  const { today, waiting, learned, total } = deck.data

  return (
    <div className="max-w-2xl">
      <Link to={`/courses/${courseId}`} className={cn(link, 'wrap-anywhere')}>
        Back to {course.data.title}
      </Link>
      <h1 className="mt-3 text-4xl font-extrabold tracking-tight">Review cards</h1>
      <p className="mt-2 text-muted">
        Your wrong answers and key sentences from your own notes. Each time you know a card, it stays away
        longer: 1, 3, 7, 14, then 30 days. All of them come back before your exam.
      </p>
      {total > 0 && (
        <p className="mt-2">
          {learned} of {plural(total, 'card')} learned.{' '}
          <Link to={`/courses/${courseId}/mistakes`} className={link}>
            See all your mistakes
          </Link>
        </p>
      )}
      <div className="mt-8">
        {total === 0 ? (
          <Empty title="No cards yet">
            <p className="mb-5">
              Cards are made by themselves from your topic map and from questions you get wrong. Build the
              map first.
            </p>
            <Link to={`/courses/${courseId}/topics`} className={buttonClass()}>
              Go to topics
            </Link>
          </Empty>
        ) : today.length === 0 ? (
          <Empty title="Nothing to review today">
            <p className="mb-5">You did all the cards for now. Answer new questions, or come back tomorrow.</p>
            <Link to={`/courses/${courseId}/tests`} className={buttonClass()}>
              Go to practice tests
            </Link>
          </Empty>
        ) : (
          <Cards
            key={deck.dataUpdatedAt}
            courseId={courseId}
            cards={today}
            more={waiting - today.length}
            loading={deck.isFetching}
            onMore={() => void deck.refetch()}
          />
        )}
      </div>
    </div>
  )
}

type Props = { courseId: string; cards: Card[]; more: number; loading: boolean; onMore: () => void }

function Cards({ courseId, cards, more, loading, onMore }: Props) {
  const [round, setRound] = useState(() => startRound(cards))
  const [turn, setTurn] = useState(0)
  const review = useReviewCard(courseId)
  const card = round.left[0]

  if (!card)
    return (
      <div role="status" className="rounded-2xl border border-line bg-surface p-6">
        <p className="text-2xl font-bold">You finished this round</p>
        <p className="mt-2 mb-5">
          {plural(round.known, 'card')} done.{' '}
          {round.repeated.length > 0
            ? `${round.repeated.length} needed another look and come${round.repeated.length === 1 ? 's' : ''} back tomorrow.`
            : 'You knew every one at the first try.'}
        </p>
        <div className="flex flex-wrap gap-3">
          {more > 0 && (
            <Button busy={loading} onClick={onMore}>
              Next {Math.min(more, 20)} cards
            </Button>
          )}
          <Link to={`/courses/${courseId}/plan`} className={buttonClass(more > 0 ? 'secondary' : 'primary')}>
            Go to your study plan
          </Link>
        </div>
      </div>
    )

  const again = round.repeated.includes(cardId(card))
  return (
    <>
      <p className="mb-3 font-semibold" role="status">
        {round.known} of {cards.length} done
        {again && ' · One more try'}
      </p>
      <FormError error={review.error} />
      <Side
        key={turn}
        card={card}
        courseId={courseId}
        busy={review.isPending}
        onDone={async (right) => {
          // Only the first try of the day counts. The server keeps to that too.
          if (!again) await review.mutateAsync({ card, right })
          setRound(after(round, right))
          setTurn(turn + 1)
        }}
      />
    </>
  )
}

type SideProps = { card: Card; courseId: string; busy: boolean; onDone: (right: boolean) => Promise<void> }

function Side({ card, courseId, busy, onDone }: SideProps) {
  const [choice, setChoice] = useState<string | null>(null)
  const [open, setOpen] = useState(false)
  const choices: [string, string][] | null = !card.key
    ? null
    : card.type === 'true_false'
      ? [
          ['true', 'True'],
          ['false', 'False'],
        ]
      : card.options.map((text, i) => [String(i), text])
  const right = choice === card.key
  // A failed save shows its message, and the button can be pressed again.
  const done = (knew: boolean) => void onDone(knew).catch(() => undefined)

  return (
    <div className="rounded-2xl border border-line bg-surface p-6">
      <p className="text-sm text-muted wrap-anywhere">
        {card.question_id ? 'You got this wrong before' : 'From your notes'} · {card.topic}
      </p>
      {choices ? (
        <fieldset disabled={open} className="mt-2">
          <legend className="text-xl font-bold whitespace-pre-wrap wrap-anywhere">{card.front}</legend>
          <div className="mt-4 space-y-2">
            {choices.map(([value, text]) => (
              <label
                key={value}
                className={cn(
                  'flex min-h-11 items-start gap-3 rounded-lg border border-line px-3 py-2.5',
                  choice === value ? 'border-brand bg-brand/5' : 'hover:bg-page',
                )}
              >
                <input
                  type="radio"
                  name="choice"
                  className="mt-0.5 size-5 shrink-0 accent-brand"
                  checked={choice === value}
                  onChange={() => setChoice(value)}
                />
                <span className="wrap-anywhere">{text}</span>
              </label>
            ))}
          </div>
        </fieldset>
      ) : (
        <h2 className="mt-2 text-xl font-bold whitespace-pre-wrap wrap-anywhere">
          {card.question_id ? card.front : `What do your notes say about this: ${card.front}?`}
        </h2>
      )}

      {open && (
        <div className="mt-5 space-y-3 border-t border-line pt-5">
          {choices && <p className="text-lg font-bold">{right ? 'Right' : 'Not right'}</p>}
          <p className="whitespace-pre-line wrap-anywhere">
            {card.question_id && <span className="font-semibold">Right answer: </span>}
            {card.answer}
          </p>
          {card.explanation && <p className="whitespace-pre-wrap wrap-anywhere">{card.explanation}</p>}
          {card.source &&
            (card.question_id && card.source.quote ? (
              <Passage courseId={courseId} passage={card.source} />
            ) : (
              <Link
                to={`/courses/${courseId}/materials/${card.source.material_id}?page=${card.source.page_no}`}
                className={cn(link, 'inline-block text-sm wrap-anywhere')}
              >
                {card.source.material_name}, {card.source.page_label}
              </Link>
            ))}
        </div>
      )}

      <div className="mt-6 flex flex-wrap gap-3">
        {!open ? (
          choices ? (
            <>
              <Button disabled={!choice} onClick={() => setOpen(true)}>
                Check
              </Button>
              <Button
                variant="quiet"
                onClick={() => {
                  setChoice(null)
                  setOpen(true)
                }}
              >
                I don’t know
              </Button>
            </>
          ) : (
            <Button onClick={() => setOpen(true)}>Show the answer</Button>
          )
        ) : choices ? (
          <Button busy={busy} onClick={() => done(right)}>
            Next card
          </Button>
        ) : (
          <>
            <Button busy={busy} onClick={() => done(true)}>
              I knew it
            </Button>
            <Button variant="secondary" busy={busy} onClick={() => done(false)}>
              Not yet
            </Button>
          </>
        )}
      </div>
    </div>
  )
}
