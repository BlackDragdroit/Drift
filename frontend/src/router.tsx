import { createBrowserRouter, Navigate } from 'react-router'

import { AppShell } from './components/layout/AppShell'
import { RequireAuth } from './components/layout/RequireAuth'
import { DashboardPage } from './routes/DashboardPage'
import { LoginPage } from './routes/LoginPage'
import { NotFoundPage } from './routes/NotFoundPage'
import { PlanPage } from './routes/PlanPage'
import { PracticePage } from './routes/PracticePage'
import { ReviewCardsPage } from './routes/ReviewCardsPage'
import { SettingsPage } from './routes/SettingsPage'
import { StudyPage } from './routes/StudyPage'
import { CalendarPage } from './routes/CalendarPage'
import { ExamsPage } from './routes/ExamsPage'
import { LearnHarnessPage } from './routes/LearnHarnessPage'
import { ReviewPage } from './routes/ReviewPage'
import { SubjectPage } from './routes/SubjectPage'
import { SubjectsPage } from './routes/SubjectsPage'
import { TopicPage } from './routes/TopicPage'

export const router = createBrowserRouter([
  { path: '/login', element: <LoginPage /> },
  {
    element: (
      <RequireAuth>
        <AppShell />
      </RequireAuth>
    ),
    children: [
      { path: '/', element: <DashboardPage /> },
      { path: '/subjects', element: <SubjectsPage /> },
      { path: '/subjects/:subjectId', element: <SubjectPage /> },
      { path: '/plans/:planId', element: <PlanPage /> },
      { path: '/plans/:planId/topic/:nodeId', element: <TopicPage /> },
      { path: '/plans/:planId/:view', element: <PlanPage /> },
      { path: '/jobs/:jobId/review', element: <ReviewPage /> },
      { path: '/practice', element: <PracticePage /> },
      { path: '/review', element: <ReviewCardsPage /> },
      { path: '/study', element: <StudyPage /> },
      { path: '/exams', element: <ExamsPage /> },
      { path: '/calendar', element: <CalendarPage /> },
      { path: '/learnharness', element: <LearnHarnessPage /> },
      { path: '/settings', element: <SettingsPage /> },
      { path: '/index.html', element: <Navigate to="/" replace /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
])
