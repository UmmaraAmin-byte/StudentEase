import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { Link } from 'react-router'

import { api, call } from '../lib/api'

/** Shows its content only if AI features work and the student allowed them. */
export function NeedsAi({ what, children }: { what: string; children: ReactNode }) {
  const consents = useQuery({ queryKey: ['consents'], queryFn: () => call(api.GET('/api/v1/me/consents')) })
  if (!consents.data) return null
  if (!consents.data.ai_available)
    return <p className="my-6">The AI service is not set up on this server yet, so {what} is not available.</p>
  if (!consents.data.course_llm)
    return (
      <p className="my-6">
        This uses Google Gemini, which needs your permission first.{' '}
        <Link to="/profile" className="font-semibold text-brand underline">
          Choose in your profile
        </Link>
      </p>
    )
  return children
}
