import type { ReactNode } from 'react'
import { Link } from 'react-router'

import { Logo } from '../../app/layout'
import { LoadError, Loading } from '../../components/ui/states'
import { rupees } from '../../lib/access'
import { useSite } from '../../lib/site'

// Change TERMS_VERSION in backend/app/services/access.py together with these texts.
const DATED = '1 January 2027'

type Site = NonNullable<ReturnType<typeof useSite>['data']>

export function LegalLinks() {
  return (
    <nav aria-label="Legal" className="flex flex-wrap gap-x-6 text-muted">
      {[
        ['/terms', 'Terms of use'],
        ['/privacy', 'Privacy notice'],
      ].map(([to, label]) => (
        <Link key={to} to={to} className="py-3 underline underline-offset-2 hover:text-ink">
          {label}
        </Link>
      ))}
    </nav>
  )
}

function Page({ title, children }: { title: string; children: (site: Site) => ReactNode }) {
  const site = useSite()
  return (
    <div className="mx-auto min-h-dvh max-w-3xl px-4 sm:px-6">
      <header className="py-5">
        <Link to="/">
          <Logo />
        </Link>
      </header>
      <main className="pb-16">
        <h1 className="mt-6 text-4xl font-extrabold tracking-tight">{title}</h1>
        {site.error ? (
          <LoadError error={site.error} onRetry={() => site.refetch()} />
        ) : site.data ? (
          <>
            <p className="mt-3 text-muted">From {DATED}</p>
            <div className="mt-8 space-y-8">{children(site.data)}</div>
          </>
        ) : (
          <Loading label="Loading…" />
        )}
      </main>
      <LegalLinks />
    </div>
  )
}

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-3 leading-relaxed [&_li]:ml-5 [&_li]:list-disc [&_ul]:space-y-2">
      <h2 className="text-2xl font-bold">{title}</h2>
      {children}
    </section>
  )
}

function Operator({ site }: { site: Site }) {
  if (!site.operator_name || !site.operator_contact)
    return (
      <p className="rounded-lg bg-danger-soft px-4 py-3 text-danger">
        The operator of this server has not entered a name and contact yet.
      </p>
    )
  return (
    <p>
      {site.operator_name} runs this site. Contact: <span className="wrap-anywhere">{site.operator_contact}</span>
    </p>
  )
}

export function TermsPage() {
  return (
    <Page title="Terms of use">
      {(site) => (
        <>
          <Part title="Who we are">
            <Operator site={site} />
          </Part>
          <Part title="Who may use ExamReady">
            <p>You must be 18 or older. One account is for one person. Keep your password to yourself.</p>
          </Part>
          <Part title="What it does, and what it cannot promise">
            <p>
              ExamReady reads your course material and helps you prepare for exams. Answers, questions,
              marks and study plans are made with the help of AI and can be wrong. Check important things in
              your own material or with your teacher.
            </p>
            <p>
              The estimates of what you know come from a statistical model. They are not a promise of a mark,
              and a real exam can ask other things.
            </p>
          </Part>
          <Part title="Your documents">
            <ul>
              <li>They stay yours. You allow us to store and process them only to provide the app to you.</li>
              <li>Upload only what you may use, such as your own notes or material given to you for study.</li>
              <li>Do not upload personal or confidential information about other people.</li>
              <li>Follow your university’s rules. Do not use ExamReady during an exam or to submit its words as yours.</li>
            </ul>
          </Part>
          {site.price_pkr > 0 && (
            <Part title="Price">
              <ul>
                <li>
                  New students can try everything for {site.trial_days} days without paying. No card is needed.
                </li>
                <li>
                  After that, a pass costs {rupees(site.price_pkr)} and lasts {site.pass_days} days. It does not
                  renew by itself, so there is nothing to cancel.
                </li>
                <li>
                  Without a pass you can still read, download and delete everything you have. Uploads and AI
                  features stop.
                </li>
                <li>
                  If you are not satisfied, write to us within 7 days of paying and you get your money back.
                </li>
              </ul>
            </Part>
          )}
          <Part title="Fair use">
            <p>
              AI requests are limited for each student and each day, so that there is enough for everyone. Do
              not attack the site, copy it with programs, or share your account. We may close an account that
              does. You can delete yours at any time in your profile.
            </p>
          </Part>
          <Part title="When something goes wrong">
            <p>
              We work to keep the site available and your data safe, but it can be unavailable at times. Keep
              your own copy of important documents. Nothing here limits the rights that the law gives you.
            </p>
          </Part>
          <Part title="Changes">
            <p>If these terms change, you are asked to accept the new ones when you next log in.</p>
          </Part>
        </>
      )}
    </Page>
  )
}

export function PrivacyPage() {
  return (
    <Page title="Privacy notice">
      {(site) => (
        <>
          <Part title="Who is responsible">
            <Operator site={site} />
          </Part>
          <Part title="What we store">
            <ul>
              <li>Your name, email, time zone and what you enter in your profile. Your password is stored only as a one-way hash.</li>
              <li>Your semesters, courses, exam dates and the documents you upload.</li>
              <li>Your questions to the assistant, tests, answers, marks, estimates and study plans.</li>
              {site.price_pkr > 0 && (
                <li>When you paid, and how much. Card numbers never reach us.</li>
              )}
            </ul>
            <p>
              We use this only to run the app for you. We do not sell it and we show no advertising. Other
              students cannot see it. The person who runs the site sees names, emails and totals in the app,
              not your documents.
            </p>
          </Part>
          <Part title="What goes to Google, if you allow it">
            <p>
              AI features send passages of your documents, your questions, answers, goals and test results to
              Google Gemini. This is off until you allow it in your profile, and you can turn it off at any
              time. Your name and email are not sent.
            </p>
            {site.free_key ? (
              <p className="font-semibold">
                This server uses the free version of Gemini. Google may use what is sent to improve its
                products, and people at Google may read it.
              </p>
            ) : (
              <p>
                This server uses the paid version of Gemini. Under its terms, Google does not use what is sent
                to improve its products. It can keep it for a limited time to detect abuse.
              </p>
            )}
          </Part>
          <Part title="What our own model learns from, if you allow it">
            <p>
              The app has its own model that estimates what you know. If you allow it, it learns from your
              answers: whether each was right, its time, format and level. Your name, the questions and your
              words are not copied, and nothing of this leaves the app. When you turn it off, the copies are
              deleted and the next training no longer uses them.
            </p>
          </Part>
          <Part title="Who else receives data">
            <ul>
              {site.price_pkr > 0 && site.pays_online && (
                <li>Safepay handles payments. You enter your details on its page, under its own privacy terms.</li>
              )}
              {site.sends_email && (
                <li>An email service delivers messages about your account to your address.</li>
              )}
              <li>The company that hosts the server stores the data for us.</li>
            </ul>
          </Part>
          <Part title="Improving the predictions">
            <p>
              Only if you allow it, we copy whether an answer was right, its time, format and level, without
              your name, the question or your words. Turning it off deletes the copies.
            </p>
          </Part>
          <Part title="How long we keep it">
            <p>
              Until you delete it. When you delete your account, your data is removed at once and disappears
              from backups within 30 days.
              {site.price_pkr > 0 && ' Records of sales stay for bookkeeping, without your name.'}
            </p>
          </Part>
          <Part title="Your choices">
            <p>
              In your profile you can correct your details, download everything we hold about you, withdraw each
              permission and delete your account. For anything else, write to us.
            </p>
          </Part>
          <Part title="Cookies">
            <p>We set one cookie, which keeps you logged in. There is no tracking.</p>
          </Part>
        </>
      )}
    </Page>
  )
}
