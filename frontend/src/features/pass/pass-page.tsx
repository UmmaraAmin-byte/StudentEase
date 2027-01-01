import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router'

import { useMe } from '../../app/session'
import { Button, buttonClass } from '../../components/ui/button'
import { FormError, LoadError, Loading } from '../../components/ui/states'
import { api, call } from '../../lib/api'
import { daysLeft, longDate, rupees } from '../../lib/access'
import { useSite } from '../../lib/site'

const card = 'max-w-xl rounded-2xl border border-line bg-surface p-6'

/** After Safepay sends the student back. It can take a moment until the payment is confirmed. */
function Returned({ tracker }: { tracker: string }) {
  const queries = useQueryClient()
  const check = useQuery({
    queryKey: ['payment', tracker],
    queryFn: async () => {
      const { paid } = await call(api.POST('/api/v1/me/pass/check', { body: { tracker } }))
      if (paid) await queries.invalidateQueries({ queryKey: ['me'] })
      return paid
    },
    refetchInterval: ({ state }) => (state.data || state.dataUpdateCount > 20 ? false : 3000),
    staleTime: 0,
  })
  if (check.error)
    return (
      <div className="mb-6 max-w-xl">
        <LoadError error={check.error} onRetry={() => check.refetch()} />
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
    mutationFn: () => call(api.POST('/api/v1/me/pass')),
    onSuccess: ({ url }) => window.location.assign(url),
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
      {tracker && <Returned tracker={tracker} />}
      {query.has('cancelled') && (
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
                <p className="mb-4 font-medium">Payments are in test mode. No real money is taken.</p>
              )}
              <Button busy={buy.isPending || buy.isSuccess} onClick={() => buy.mutate()}>
                Pay with Safepay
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
