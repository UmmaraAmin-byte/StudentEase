import createClient, { type Middleware } from 'openapi-fetch'

import type { components, paths } from './api-types'

export type User = components['schemas']['UserOut']
export type Semester = components['schemas']['SemesterOut']
export type Course = components['schemas']['CourseOut']
export type ExamFormat = components['schemas']['ExamFormat']
export type Material = components['schemas']['MaterialOut']
export type Category = components['schemas']['Category']
export type MaterialStatus = components['schemas']['Status']
export type DocumentPage = components['schemas']['PageOut']
export type TopicMap = components['schemas']['MapOut']
export type Topic = components['schemas']['TopicOut']
export type TopicLink = components['schemas']['LinkRow']
export type PassageRef = components['schemas']['PassageRef']
export type Conversation = components['schemas']['ConversationOut']
export type Depth = components['schemas']['Depth']
export type Message = components['schemas']['MessageOut']
export type Assessment = components['schemas']['AssessmentOut']
export type AssessmentDetail = components['schemas']['AssessmentDetail']
export type NewAssessment = components['schemas']['AssessmentIn']
export type Question = components['schemas']['QuestionOut']
export type MarkedQuestion = components['schemas']['MarkedOut']
export type QuestionType = components['schemas']['QuestionType']
export type Mastery = components['schemas']['MasteryOut']
export type TopicMastery = components['schemas']['TopicMastery']
export type Consents = components['schemas']['ConsentsOut']
export type Plan = components['schemas']['PlanOut']
export type PlanPage = components['schemas']['PlanPage']
export type Card = components['schemas']['CardOut']
export type Study = components['schemas']['StudyOut']
export type StudyTask = components['schemas']['TaskOut']
export type TodayTask = components['schemas']['TodayTask']
export type Run = components['schemas']['RunOut']
export type RunDetail = components['schemas']['RunDetail']
export type CallStatus = components['schemas']['CallStatus']
export type Notice = components['schemas']['NoticeOut']
export type Readiness = components['schemas']['ReadinessOut']
export type CourseReadiness = components['schemas']['CourseReadiness']
export type Grading = components['schemas']['GradingOut']
export type CourseMarks = components['schemas']['CourseMarksOut']
export type GradedPart = components['schemas']['GradedPart']
export type Band = components['schemas']['Band']
export type Paper = components['schemas']['Paper']
export type PaperPlan = components['schemas']['PaperOut']
export type ModelPageData = components['schemas']['ModelPage']
export type TrainingRun = components['schemas']['TrainingRunOut']
export type ExamPrediction = components['schemas']['ExamPrediction']
export type HistoryEvent = components['schemas']['EventOut']

export type AssignmentRow = components['schemas']['AssignmentOut']
export type AssignmentDetail = components['schemas']['AssignmentDetail']
export type NewAssignment = components['schemas']['AssignmentIn']
export type AssignmentPart = components['schemas']['PartOut']
export type NumberedSource = components['schemas']['NumberedSource']
export type Template = components['schemas']['TemplateOut']
export type TemplateDetail = components['schemas']['TemplateDetail']
export type TemplatePatch = components['schemas']['TemplatePatch']

export class ApiError extends Error {
  status: number
  fields: Record<string, string>
  constructor(status: number, message: string, fields: Record<string, string> = {}) {
    super(message)
    this.status = status
    this.fields = fields
  }
}

/** What the host puts in front of every address. Empty, except on Streamlit Community Cloud. */
const PREFIX: string = import.meta.env.VITE_PATH_PREFIX ?? ''

// Streamlit's proxy drops the Authorization header, and cloud/examready_cloud.py changes this back.
const LOGIN_HEADER = PREFIX ? 'X-Xsrftoken' : 'Authorization'

// Kept in memory only. The refresh token sits in a cookie that scripts cannot read.
let accessToken: string | null = null
let onSignedOut = () => {}

export function setAccessToken(token: string | null) {
  accessToken = token
}

export function whenSignedOut(callback: () => void) {
  onSignedOut = callback
}

/** Streamlit's proxy replaces many errors, so there the real status comes in the content type. */
async function send(input: RequestInfo, init?: RequestInit): Promise<Response> {
  const response = await fetch(input, init)
  const status = /; status=(\d{3})$/.exec(response.headers.get('content-type') ?? '')?.[1]
  if (!status) return response
  return new Response(response.body, { status: Number(status), headers: response.headers })
}

let refreshing: Promise<boolean> | null = null

/** Renew the session. The lock stops two tabs from using the same refresh token at once. */
export function refreshSession(): Promise<boolean> {
  const renew = async () => {
    const response = await send(`${PREFIX}/api/v1/auth/refresh`, { method: 'POST' })
    if (response.ok) accessToken = (await response.json()).access_token
    else if (response.status === 401) accessToken = null
    else throw new ApiError(response.status, 'The server is not responding. Try again in a moment.')
    return response.ok
  }
  refreshing ??= (
    navigator.locks ? navigator.locks.request('examready-refresh', renew) : renew()
  ).finally(() => {
    refreshing = null
  }) as Promise<boolean>
  return refreshing
}

const session: Middleware = {
  onRequest({ request }) {
    if (accessToken) request.headers.set(LOGIN_HEADER, `Bearer ${accessToken}`)
    return request
  },
}

async function fetchWithRenewal(request: Request): Promise<Response> {
  const retry = request.clone()
  const response = await send(request)
  if (response.status !== 401 || request.url.includes('/auth/')) return response
  if (!(await refreshSession())) {
    onSignedOut()
    return response
  }
  retry.headers.set(LOGIN_HEADER, `Bearer ${accessToken}`)
  return send(retry)
}

export const api = createClient<paths>({
  baseUrl: window.location.origin + PREFIX,
  fetch: fetchWithRenewal,
})
api.use(session)

type Result<T> = { data?: T; error?: unknown; response: Response }

/** Return the data, or throw an ApiError that a form can show. */
export async function call<T>(request: Promise<Result<T>>): Promise<T> {
  let result: Result<T>
  try {
    result = await request
  } catch (error) {
    if (error instanceof ApiError) throw error
    throw new ApiError(0, 'Could not reach the server. Check your connection and try again.')
  }
  if (result.response.ok) return result.data as T
  const body = (result.error as { error?: { message?: string; fields?: Record<string, string> } })
    ?.error
  throw new ApiError(
    result.response.status,
    body?.message ?? 'The server is not responding. Try again in a moment.',
    body?.fields ?? {},
  )
}
