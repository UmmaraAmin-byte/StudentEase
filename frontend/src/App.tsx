import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Link, Route, Routes } from 'react-router'

import { PublicOnly, StudentLayout } from './app/layout'
import { SessionProvider } from './app/session'
import { LoginPage, RegisterPage } from './features/auth/auth-pages'
import { ConfirmPage, ForgotPage, ResetPage } from './features/auth/link-pages'
import { AdminPage } from './features/admin/admin-page'
import { PrivacyPage, TermsPage } from './features/legal/legal-pages'
import { PassPage } from './features/pass/pass-page'
import { AssignmentPage } from './features/assignments/assignment-page'
import { AssignmentsPage } from './features/assignments/assignments-page'
import { TemplatePage } from './features/assignments/template-page'
import { AssistantPage } from './features/assistant/assistant-page'
import { TestPage } from './features/tests/test-page'
import { TestsPage } from './features/tests/tests-page'
import { CoursePage } from './features/courses/course-page'
import { DashboardPage } from './features/dashboard/dashboard-page'
import { LandingPage } from './features/landing/landing-page'
import { GradesPage } from './features/marks/grades-page'
import { MarksPage } from './features/marks/marks-page'
import { MaterialPage } from './features/materials/material-page'
import { ProgressPage } from './features/progress/progress-page'
import { ProfilePage } from './features/profile/profile-page'
import { SamplesPage } from './features/samples/samples-page'
import { SemestersPage } from './features/semesters/semesters-page'
import { TopicsPage } from './features/topics/topics-page'
import { ModelPage } from './features/model/model-page'
import { NotificationsPage } from './features/notifications/notifications-page'
import { AgentsPage } from './features/agents/agents-page'
import { RunPage } from './features/agents/run-page'
import { PlanPage } from './features/plan/plan-page'
import { StudyPage } from './features/plan/study-page'
import { MistakesPage } from './features/review/mistakes-page'
import { ReviewPage } from './features/review/review-page'
import { SheetPage } from './features/review/sheet-page'
import { HistoryPage } from './features/history/history-page'
import { ApiError } from './lib/api'
import { KeepPlace } from './lib/place'

const queries = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      // Asking again helps with a lost connection, not with a refusal.
      retry: (count, error) =>
        count < 2 && (!(error instanceof ApiError) || error.status === 0 || error.status >= 500),
    },
  },
})

function NotFound() {
  return (
    <main className="px-4 py-24 text-center">
      <h1 className="text-3xl font-bold">Page not found</h1>
      <Link to="/" className="mt-4 inline-block font-semibold text-brand underline">
        Go to the start page
      </Link>
    </main>
  )
}

export default function App() {
  return (
    <QueryClientProvider client={queries}>
      <SessionProvider>
        <BrowserRouter basename={import.meta.env.BASE_URL}>
          <KeepPlace />
          <Routes>
            <Route element={<PublicOnly />}>
              <Route index element={<LandingPage />} />
              <Route path="login" element={<LoginPage />} />
              <Route path="register" element={<RegisterPage />} />
              <Route path="forgot" element={<ForgotPage />} />
            </Route>
            <Route path="reset" element={<ResetPage />} />
            <Route path="confirm" element={<ConfirmPage />} />
            <Route path="terms" element={<TermsPage />} />
            <Route path="privacy" element={<PrivacyPage />} />
            <Route element={<StudentLayout />}>
              <Route path="dashboard" element={<DashboardPage />} />
              <Route path="semesters" element={<SemestersPage />} />
              <Route path="courses/:courseId" element={<CoursePage />} />
              <Route path="courses/:courseId/topics" element={<TopicsPage />} />
              <Route path="courses/:courseId/assistant/:conversationId?" element={<AssistantPage />} />
              <Route path="courses/:courseId/assignments" element={<AssignmentsPage />} />
              <Route path="courses/:courseId/assignments/:assignmentId" element={<AssignmentPage />} />
              <Route path="courses/:courseId/templates/:templateId" element={<TemplatePage />} />
              <Route path="grades" element={<GradesPage />} />
              <Route path="courses/:courseId/marks" element={<MarksPage />} />
              <Route path="courses/:courseId/progress" element={<ProgressPage />} />
              <Route path="courses/:courseId/plan" element={<PlanPage />} />
              <Route path="courses/:courseId/agents" element={<AgentsPage />} />
              <Route path="courses/:courseId/agents/:runId" element={<RunPage />} />
              <Route path="notifications" element={<NotificationsPage />} />
              <Route path="courses/:courseId/review" element={<ReviewPage />} />
              <Route path="courses/:courseId/mistakes" element={<MistakesPage />} />
              <Route path="courses/:courseId/sheet" element={<SheetPage />} />
              <Route path="courses/:courseId/study/:taskId" element={<StudyPage />} />
              <Route path="courses/:courseId/tests" element={<TestsPage />} />
              <Route path="courses/:courseId/tests/:testId" element={<TestPage />} />
              <Route path="courses/:courseId/materials/:materialId" element={<MaterialPage />} />
              <Route path="history" element={<HistoryPage />} />
              <Route path="model" element={<ModelPage />} />
              <Route path="profile" element={<ProfilePage />} />
              <Route path="pass" element={<PassPage />} />
              <Route path="samples" element={<SamplesPage />} />
              <Route path="admin" element={<AdminPage />} />
            </Route>
            <Route path="*" element={<NotFound />} />
          </Routes>
        </BrowserRouter>
      </SessionProvider>
    </QueryClientProvider>
  )
}
