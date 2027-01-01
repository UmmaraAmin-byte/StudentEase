import { Check } from 'lucide-react'
import { Link } from 'react-router'

import { buttonClass } from '../../components/ui/button'
import { useMaterials } from '../materials/queries'
import { usePlan } from '../plan/queries'
import { useTests } from '../tests/queries'
import { useTopicMap } from '../topics/queries'

/** The way from an empty course to a study plan. It disappears when every step is done. */
export function FirstSteps({ courseId, onCoursePage }: { courseId: string; onCoursePage?: boolean }) {
  const materials = useMaterials(courseId).data
  const map = useTopicMap(courseId).data
  const tests = useTests(courseId).data
  const plan = usePlan(courseId).data
  if (!materials || !map || !tests || !plan) return null
  const at = `/courses/${courseId}`
  const steps = [
    {
      name: 'Upload your syllabus, lectures and past papers',
      why: 'Everything in the app is made from your own documents.',
      done: materials.pages[0].items.some((m) => m.status === 'ready'),
      to: onCoursePage ? '#materials' : at,
      action: 'Upload files',
    },
    {
      name: 'Build the topic map',
      why: 'It lists what the exam covers and where your notes explain it.',
      done: map.topics.length > 0,
      to: `${at}/topics`,
      action: 'Go to topics',
    },
    {
      name: 'Take the diagnostic test',
      why: 'A short check, so that the plan starts with what you need most.',
      done: tests.some((t) => t.stage === 'finished'),
      to: `${at}/tests?mode=diagnostic`,
      action: 'Take the test',
    },
    {
      name: 'Get your study plan',
      why: 'It fits the work into the days you have until the exam.',
      done: Boolean(plan.active),
      to: `${at}/plan`,
      action: 'Make the plan',
    },
  ]
  const next = steps.findIndex((s) => !s.done)
  if (next < 0) return null
  return (
    <section aria-labelledby="steps" className="mt-8 rounded-2xl border border-line bg-surface p-5">
      <h2 id="steps" className="text-2xl font-bold">
        Your first steps
      </h2>
      <ol className="mt-4 space-y-4">
        {steps.map((s, i) => (
          <li key={s.name} className="flex gap-4">
            <span
              aria-hidden
              className={`grid size-8 shrink-0 place-items-center rounded-full font-semibold ${s.done ? 'bg-brand text-white' : 'border-2 border-field'}`}
            >
              {s.done ? <Check className="size-5" /> : i + 1}
            </span>
            <div>
              <p className="font-semibold">
                {s.name}
                {s.done && <span className="font-normal text-muted"> (done)</span>}
              </p>
              {i === next && (
                <>
                  <p className="mb-3 text-muted">{s.why}</p>
                  {s.to.startsWith('#') ? (
                    <a href={s.to} className={buttonClass()}>
                      {s.action}
                    </a>
                  ) : (
                    <Link to={s.to} className={buttonClass()}>
                      {s.action}
                    </Link>
                  )}
                </>
              )}
            </div>
          </li>
        ))}
      </ol>
    </section>
  )
}
