import { Link } from 'react-router'

import { Logo } from '../../app/layout'
import { buttonClass } from '../../components/ui/button'
import { rupees } from '../../lib/access'
import { useSite } from '../../lib/site'
import { LegalLinks } from '../legal/legal-pages'

const steps = [
  [
    'Upload your course',
    'Lectures, past papers, the syllabus, even photos of handwriting. ExamReady reads them and lists the topics of your exam, with what is missing.',
  ],
  [
    'Find out what you know',
    'Practice quizzes and timed mock exams come from your own material. After a few answers you see an estimate for each topic, with its uncertainty.',
  ],
  [
    'Follow a plan that adapts',
    'You get a day-by-day plan inside the time you have. It changes with your results, and big changes need your approval.',
  ],
]

const facts = [
  ['Answers with sources', 'The assistant answers from your documents and shows the page. If the answer is not there, it says so.'],
  ['Private to you', 'Other students cannot see your records. Nothing goes to the AI before you allow it, and you can download or delete everything.'],
]

export function LandingPage() {
  const site = useSite().data
  return (
    <div className="mx-auto min-h-dvh max-w-6xl px-4 sm:px-6">
      <header className="flex items-center justify-between py-5">
        <Logo />
        <Link to="/login" className={buttonClass('quiet')}>
          Log in
        </Link>
      </header>
      <main>
        <section className="max-w-3xl py-16 sm:py-24">
          <h1 className="text-5xl leading-[1.05] font-extrabold tracking-tight sm:text-7xl">
            Know what to study <span className="marked">next</span>.
          </h1>
          <p className="mt-6 max-w-xl text-lg text-muted">
            ExamReady reads your course material, tests what you know and plans your days until the exam.
          </p>
          {site?.signups_open === false ? (
            <p className="mt-8 font-semibold">New accounts are closed at the moment.</p>
          ) : (
            <Link to="/register" className={buttonClass('primary', 'mt-8 px-6 text-lg')}>
              Create an account
            </Link>
          )}
          {!!site?.price_pkr && (
            <p className="mt-4 text-muted">
              Free for {site.trial_days} days, without a card. Then {rupees(site.price_pkr)} for{' '}
              {site.pass_days} days, with no automatic renewal.
            </p>
          )}
        </section>
        <ol className="grid gap-8 border-t border-line py-12 md:grid-cols-3">
          {steps.map(([title, text]) => (
            <li key={title}>
              <h2 className="text-xl font-bold">{title}</h2>
              <p className="mt-2 text-muted">{text}</p>
            </li>
          ))}
        </ol>
        <section className="grid gap-8 border-t border-line py-12 md:grid-cols-2">
          {facts.map(([title, text]) => (
            <div key={title}>
              <h2 className="text-xl font-bold">{title}</h2>
              <p className="mt-2 max-w-prose text-muted">{text}</p>
            </div>
          ))}
          <p className="max-w-prose text-muted md:col-span-2">
            AI can be wrong, and an estimate is not a promise of a mark. Check important things in your own
            material.
          </p>
        </section>
      </main>
      <footer className="border-t border-line pb-6">
        <LegalLinks />
      </footer>
    </div>
  )
}
