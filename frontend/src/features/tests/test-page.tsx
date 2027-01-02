import { Link, useNavigate, useParams } from 'react-router'

import { Button } from '../../components/ui/button'
import { FormError, LoadError, Loading } from '../../components/ui/states'
import type { AssessmentDetail } from '../../lib/api'
import { Exam } from './exam'
import { levelNames, plural, testName, typeNames } from './names'
import { useDeleteTest, useStart, useSubmit, useTest } from './queries'
import { Quiz } from './quiz'
import { Result } from './result'

export function TestPage() {
  const { courseId = '', testId = '' } = useParams()
  const test = useTest(testId)
  if (test.error) return <LoadError error={test.error} onRetry={() => test.refetch()} />
  if (!test.data) return <Loading label="Loading the test…" />
  const { stage, mode, note } = test.data

  return (
    <>
      <Link to={`/courses/${courseId}/tests`} className="font-semibold text-brand underline">
        All tests
      </Link>
      <h1 className="mt-3 mb-6 text-4xl font-extrabold tracking-tight">{testName(test.data)}</h1>
      {stage === 'preparing' && (
        <p role="status">Writing questions from your documents. This takes up to a few minutes. You can leave this page.</p>
      )}
      {(stage === 'ready' || stage === 'failed') && <Before courseId={courseId} test={test.data} />}
      {stage === 'in_progress' && (mode === 'quiz' ? <Quiz courseId={courseId} test={test.data} /> : <Exam test={test.data} />)}
      {stage === 'marking' && <Marking id={testId} note={note} />}
      {stage === 'finished' && <Result courseId={courseId} testId={testId} />}
    </>
  )
}

function Before({ courseId, test }: { courseId: string; test: AssessmentDetail }) {
  const navigate = useNavigate()
  const start = useStart(test.id)
  const remove = useDeleteTest(() => navigate(`/courses/${courseId}/tests`, { replace: true }))
  const facts = [
    plural(test.question_count, 'question'),
    test.minutes && plural(test.minutes, 'minute'),
    test.level && levelNames[test.level],
    test.types.map((t) => typeNames[t]).join(', '),
  ]
  return (
    <div className="max-w-xl space-y-5">
      <FormError error={start.error ?? remove.error} />
      {test.stage === 'failed' ? (
        <p>{test.note}</p>
      ) : (
        <>
          <p className="text-lg font-semibold">{facts.filter(Boolean).join(' · ')}</p>
          {test.note && <p>{test.note}</p>}
          {test.minutes && (
            <p>
              The clock starts when you press Start and does not stop if you close the page. Your
              answers are saved as you write.
            </p>
          )}
        </>
      )}
      <div className="flex flex-wrap gap-3">
        {test.stage === 'ready' && (
          <Button busy={start.isPending} onClick={() => start.mutate()}>
            Start
          </Button>
        )}
        <Button variant="quiet" className="text-danger" busy={remove.isPending} onClick={() => remove.mutate(test.id)}>
          Delete
        </Button>
      </div>
    </div>
  )
}

function Marking({ id, note }: { id: string; note: string | null }) {
  const again = useSubmit(id)
  if (!note) return <p role="status">Your answers are saved. The written ones are being marked, which takes about a minute.</p>
  return (
    <div className="space-y-4">
      <p>Your answers are saved, but not all of them are marked yet. {note}</p>
      <FormError error={again.error} />
      <Button busy={again.isPending} onClick={() => again.mutate()}>
        Try marking again
      </Button>
    </div>
  )
}
