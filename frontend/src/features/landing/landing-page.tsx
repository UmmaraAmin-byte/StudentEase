import { Link } from 'react-router'

import { Logo } from '../../app/layout'
import { buttonClass } from '../../components/ui/button'

const built = [
  ['Every course in one place', 'Keep your semesters and courses together, with exam format and target grade.'],
  ['See what comes first', 'Your exams appear on one line, in order, with the days left for each.'],
  ['Private to you', 'Your records are checked twice, in the app and in the database, before anyone sees them.'],
]

export function LandingPage() {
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
            Know which exam needs you <span className="marked">next</span>.
          </h1>
          <p className="mt-6 max-w-xl text-lg text-muted">
            ExamReady organises your semesters, courses and exam dates, so you can see how much time
            each one has left.
          </p>
          <Link to="/register" className={buttonClass('primary', 'mt-8 px-6 text-lg')}>
            Create an account
          </Link>
        </section>
        <section className="grid gap-8 border-t border-line py-12 md:grid-cols-3">
          {built.map(([title, text]) => (
            <div key={title}>
              <h2 className="text-xl font-bold">{title}</h2>
              <p className="mt-2 text-muted">{text}</p>
            </div>
          ))}
        </section>
      </main>
    </div>
  )
}
