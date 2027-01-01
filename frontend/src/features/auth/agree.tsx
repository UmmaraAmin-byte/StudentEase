import { Link } from 'react-router'

const link = 'font-semibold text-brand underline underline-offset-2'

/** Both boxes must be ticked. The browser says so if one is not. */
export function Agree() {
  return (
    <fieldset className="space-y-3">
      <legend className="sr-only">Conditions</legend>
      <label className="flex min-h-11 items-start gap-3">
        <input type="checkbox" required className="mt-1 size-5 shrink-0 accent-brand" />
        <span>I am 18 or older</span>
      </label>
      <label className="flex min-h-11 items-start gap-3">
        <input type="checkbox" required className="mt-1 size-5 shrink-0 accent-brand" />
        <span>
          I accept the{' '}
          <Link to="/terms" target="_blank" className={link}>
            terms of use
          </Link>{' '}
          and have read the{' '}
          <Link to="/privacy" target="_blank" className={link}>
            privacy notice
          </Link>
        </span>
      </label>
    </fieldset>
  )
}

export const agreed = { is_adult: true, accepts_terms: true } as const
