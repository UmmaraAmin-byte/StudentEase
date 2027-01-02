import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router'

import { useMe } from '../../app/session'
import { Button, buttonClass } from '../../components/ui/button'
import { FormError, LoadError, Loading } from '../../components/ui/states'
import { api, call } from '../../lib/api'
import { daysLeft, longDate, rupees } from '../../lib/access'
import { useSite } from '../../lib/site'

const card = 'max-w-xl rounded-2xl border border-line bg-surface p-6'

// Streamlit shows the website in a frame that may not leave for another site, so Safepay gets a tab.
const inFrame = window.parent !== window

/** Asks until Safepay confirms the payment. `url` is its page, if the student is still to pay there. */
function Confirming({ tracker, url }: { tracker: string; url?: string }) {
  const queries = useQueryClient()
  const check = useQuery({
    queryKey: ['payment', tracker],
    queryFn: async () => {
      const { paid } = await call(api.POST('/api/v1/me/pass/check', { body: { tracker } }))
      if (paid) await queries.invalidateQueries({ queryKey: ['me'] })
      return paid
    },
    // Paying takes minutes, and coming back to this tab asks at once.
    refetchInterval: ({ state }) =>
      state.data || state.dataUpdateCount > (url ? 40 : 20) ? false : url ? 15_000 : 3000,
    staleTime: 0,
  })
  if (check.error)
    return (
      <div className="mb-6 max-w-xl">
        <LoadError error={check.error} onRetry={() => check.refetch()} />
      </div>
    )
  if (url && !check.data)
    return (
      <div role="status" className={`${card} mb-6`}>
        <p className="font-semibold">Pay on Safepay's page, then come back here.</p>
        <p className="mt-2">This page shows when your payment arrives.</p>
        <a href={url} target="_blank" rel="noopener noreferrer" className={buttonClass('quiet', 'mt-3 underline')}>
          Open Safepay's page again
        </a>
      </div>
    )
  return (
    <p role="status" className={`${card} mb-6 font-semibold`}>
      {check.data
        ? 'Thank you. Your payment arrived and your pass is active.'
        : 'We are waiting for Safepay to confirm your payment. You can leave this page. Your pass starts by itself.'}
    </p>
  )
}

export function PassPage() {
  const site = useSite()
  const me = useMe()
  const [query] = useSearchParams()
  const tracker = query.get('tracker')
  const buy = useMutation({
    mutationFn: async () => {
      // Browsers open a tab only during the click, so it opens before the address is known.
      const tab = inFrame ? window.open('about:blank', '_blank') : null
      try {
        const payment = await call(api.POST('/api/v1/me/pass'))
        if (tab) {
          tab.opener = null
          tab.location.replace(payment.url)
        } else if (!inFrame) window.location.assign(payment.url)
        return payment
      } catch (problem) {
        tab?.close()
        throw problem
      }
    },
  })
  const error = site.error ?? me.error
  if (error) return <LoadError error={error} onRetry={() => void Promise.all([site.refetch(), me.refetch()])} />
  if (!site.data || !me.data) return <Loading label="Loading your pass…" />
  const { price_pkr, pass_days, pays_online, operator_contact, test_payments } = site.data
  const end = me.data.access_until
  const open = end && daysLeft(end) > 0
  return (
    <>
      <h1 className="mb-8 text-4xl font-extrabold tracking-tight">Your pass</h1>
      {buy.data ? (
        <Confirming key={buy.data.tracker} {...buy.data} />
      ) : (
        tracker && !query.has('cancelled') && <Confirming tracker={tracker} />
      )}
      {query.has('cancelled') && !buy.data && (
        <p role="status" className={`${card} mb-6`}>
          The payment was cancelled. Nothing was charged.
        </p>
      )}
      {!end ? (
        <p className={card}>{price_pkr ? 'You run this site, so you do not need a pass.' : 'This server is free to use. You do not need a pass.'}</p>
      ) : (
        <section className={card}>
          <h2 className="text-2xl font-bold">
            {open ? `Open until ${longDate(end)}` : `Ended on ${longDate(end)}`}
          </h2>
          <p className="mt-2 mb-6">
            {open
              ? 'Uploads and all AI features are open to you.'
              : 'You can still read, download and delete everything you have. Uploads and AI features need a pass.'}
          </p>
          <p>
            <span className="font-display text-4xl font-extrabold">{rupees(price_pkr)}</span>{' '}
            <span className="text-muted">for {pass_days} days</span>
          </p>
          <p className="mt-2 mb-6 text-muted">
            Paid once. It does not renew by itself.{open && ' Days you have left are added.'}
          </p>
          <FormError error={buy.error} />
          {pays_online ? (
            <>
              {test_payments && (
                <div className="mb-5 rounded-xl bg-mark/25 p-4">
                  <p className="font-semibold">Test mode: no real money is taken.</p>
                  <p className="mt-1">
                    Do not enter your own card. Use Safepay's test card 5200 0000 0000 1005, expiry 03/28, CVC 111.
                  </p>
                </div>
              )}
              <Button busy={buy.isPending} onClick={() => buy.mutate()}>
                {test_payments ? 'Try a test payment' : 'Pay with Safepay'}
              </Button>
            </>
          ) : (
            <p className="font-medium">
              To buy a pass, write to {operator_contact || 'the person who runs this site'} from the email of
              your account.
            </p>
          )}
        </section>
      )}
      <Link to="/dashboard" className={buttonClass('quiet', 'mt-6')}>
        Back to your dashboard
      </Link>
    </>
  )
}
