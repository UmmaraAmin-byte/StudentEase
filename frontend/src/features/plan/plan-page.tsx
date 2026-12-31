import { Link, useNavigate, useParams } from 'react-router'

import { NeedsAi } from '../../components/ai-notice'
import { Button, buttonClass } from '../../components/ui/button'
import { Empty, FormError, LoadError, Loading } from '../../components/ui/states'
import type { Plan, PlanPage as Page } from '../../lib/api'
import { formatDay } from '../../lib/dates'
import { useStartRun } from '../agents/queries'
import { useCourse } from '../courses/queries'
import { useDecide, usePlan, useUndo } from './queries'
import { TaskRow } from './task-row'
import { byDay } from './tasks'

export function PlanPage() {
  const { courseId = '' } = useParams()
  const course = useCourse(courseId)
  const plan = usePlan(courseId)
  const error = course.error ?? plan.error
  if (error) return <LoadError error={error} onRetry={() => (course.error ? course : plan).refetch()} />
  if (!course.data || !plan.data) return <Loading label="Loading your plan…" />
  const { active, proposal, problem, outdated, working_run_id: working } = plan.data

  return (
    <>
      <Link to={`/courses/${courseId}`} className="font-semibold text-brand underline wrap-anywhere">
        Back to {course.data.title}
      </Link>
      <h1 className="mt-3 mb-6 text-4xl font-extrabold tracking-tight">Study plan</h1>
      {problem && (
        <p role="status" className="mb-6 max-w-prose">
          {problem}{' '}
          <Link to={`/courses/${courseId}`} className="font-semibold text-brand underline">
            Go to the course
          </Link>
        </p>
      )}
      {working && (
        <p role="status" className="mb-6">
          The agents are working on this course.{' '}
          <Link to={`/courses/${courseId}/agents/${working}`} className="font-semibold text-brand underline">
            See their steps
          </Link>
        </p>
      )}
      {proposal && plan.data.approval ? (
        <Proposal page={plan.data} plan={proposal} courseId={courseId} />
      ) : (
        !problem &&
        !working && (          <NeedsAi what="making a plan">
            {!active ? (
              <Empty title="No plan yet">
                <p className="mb-5">
                  The agents rank your topics by exam share and by what you still need, and fit the work
                  into your daily study time. You approve the plan before it starts.
                </p>
                <Ask courseId={courseId} goal="Make a study plan for my exam" label="Make my study plan" />
              </Empty>
            ) : (
              outdated && (
                <div className="mb-8 rounded-2xl border border-line bg-surface p-5">
                  <p className="mb-4">
                    Your results, exam, target or study time changed since this plan was made.
                  </p>
                  <Ask
                    courseId={courseId}
                    goal="Update my study plan with my newest results"
                    label="Update my plan"
                  />
                </div>
              )
            )}
          </NeedsAi>
        )
      )}
      {active && <Active page={plan.data} plan={active} courseId={courseId} />}
    </>
  )
}

function Ask({ courseId, goal, label }: { courseId: string; goal: string; label: string }) {
  const navigate = useNavigate()
  const start = useStartRun(courseId, (run) => navigate(`/courses/${courseId}/agents/${run.id}`))
  return (
    <>
      <FormError error={start.error} />
      <Button busy={start.isPending} onClick={() => start.mutate(goal)}>
        {label}
      </Button>
    </>
  )
}

function Proposal({ page, plan, courseId }: { page: Page; plan: Plan; courseId: string }) {
  const decide = useDecide(page.approval!.id)
  return (
    <section aria-labelledby="proposal" className="mb-10 rounded-2xl border-2 border-brand bg-surface p-5">
      <h2 id="proposal" className="text-2xl font-bold">
        Proposed plan
      </h2>
      <p className="mt-1 max-w-prose">{plan.reason}</p>
      <p className="mt-3 font-semibold">It needs your approval because:</p>
      <ul className="list-disc pl-5">
        {plan.large_because.map((why) => (
          <li key={why}>{why}</li>
        ))}
      </ul>
      <div className="mt-5">
        <FormError error={decide.error} />
      </div>
      <div className="flex flex-wrap gap-3">
        <Button busy={decide.isPending} onClick={() => decide.mutate(true)}>
          Approve and start
        </Button>
        <Button variant="secondary" busy={decide.isPending} onClick={() => decide.mutate(false)}>
          No, thanks
        </Button>
      </div>
      <p className="mt-3 text-sm text-muted">
        You can move or skip tasks first. {page.active && 'Your present plan stays until you approve this one.'}
      </p>
      <Days plan={plan} today={page.today} courseId={courseId} draft />
    </section>
  )
}

function Active({ page, plan, courseId }: { page: Page; plan: Plan; courseId: string }) {
  const undo = useUndo(courseId)
  const counted = plan.tasks.filter((t) => t.status !== 'skipped')
  const done = counted.filter((t) => t.status === 'done').length
  return (
    <section aria-labelledby="active">
      <h2 id="active" className="text-2xl font-bold">
        Your plan until {formatDay(plan.exam_on)}
      </h2>
      <p className="mt-1 max-w-prose text-muted">
        {done} of {counted.length} tasks done. {plan.reason}
      </p>
      {page.can_undo && (
        <div className="mt-3">
          <FormError error={undo.error} />
          <Button variant="secondary" busy={undo.isPending} onClick={() => undo.mutate()}>
            Go back to the plan before
          </Button>
        </div>
      )}
      <Days plan={plan} today={page.today} courseId={courseId} />
      <Link to={`/courses/${courseId}/tests`} className={buttonClass('secondary', 'mt-8')}>
        Go to practice tests
      </Link>
    </section>
  )
}

type DaysProps = { plan: Plan; today: string; courseId: string; draft?: boolean }

function Days({ plan, today, courseId, draft }: DaysProps) {
  const dayBefore = new Date(`${plan.exam_on}T00:00:00Z`)
  dayBefore.setUTCDate(dayBefore.getUTCDate() - 1)
  const last = dayBefore.toISOString().slice(0, 10)
  const days = byDay(plan.tasks)
  const past = days.filter((d) => d.day < today)
  const show = (list: typeof days) =>
    list.map(({ day, tasks, minutes }) => (
      <section key={day} className="mt-6">
        <h3 className="flex flex-wrap items-baseline gap-x-3 text-lg font-bold">
          {day === today ? <span className="marked">Today</span> : weekday(day)}
          <span className="font-sans text-sm font-normal text-muted">{minutes} minutes</span>
        </h3>
        <ul className="mt-2 divide-y divide-line rounded-2xl border border-line bg-surface">
          {tasks.map((task) => (
            <TaskRow key={task.id} task={task} courseId={courseId} draft={draft} first={today} last={last} />
          ))}
        </ul>
      </section>
    ))
  return (
    <>
      {plan.left_out.length > 0 && (
        <p className="mt-4 max-w-prose">
          <strong>No time left for:</strong> {plan.left_out.join(', ')}. More study time per day in your
          profile would make room.
        </p>
      )}
      {show(days.filter((d) => d.day >= today))}
      {past.length > 0 && (
        <details className="mt-8">
          <summary className="min-h-11 cursor-pointer font-semibold text-brand">Earlier days</summary>
          {show(past)}
        </details>
      )}
    </>
  )
}

const weekday = (day: string) =>
  new Date(`${day}T00:00:00`).toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'short' })
