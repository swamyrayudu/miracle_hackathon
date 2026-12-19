import { lazy, Suspense, type ReactNode } from 'react'
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import Layout from './components/Layout'
import { Spinner } from './components/ui'
import { AuthProvider, useAuth } from './lib/auth'
import Login from './pages/Login'
import Landing from './pages/public/Landing'
import Report from './pages/public/Report'
import Track from './pages/public/Track'

// Officials' pages (charts, tables) are loaded on demand so the public report page stays small.
const Agents = lazy(() => import('./pages/app/Agents'))
const ComplaintDetail = lazy(() => import('./pages/app/ComplaintDetail'))
const Complaints = lazy(() => import('./pages/app/Complaints'))
const Dashboard = lazy(() => import('./pages/app/Dashboard'))
const Departments = lazy(() => import('./pages/app/Departments'))
const Notifications = lazy(() => import('./pages/app/Notifications'))
const Overdue = lazy(() => import('./pages/app/Overdue'))
const Tasks = lazy(() => import('./pages/app/Tasks'))

function RequireAuth({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth()
  const location = useLocation()
  if (loading) return <Spinner label="Checking your session…" />
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />
  return <Suspense fallback={<Spinner />}>{children}</Suspense>
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/report" element={<Report />} />
          <Route path="/track" element={<Track />} />
          <Route path="/track/:code" element={<Track />} />
          <Route path="/login" element={<Login />} />
          <Route path="/app" element={<RequireAuth><Layout /></RequireAuth>}>
            <Route index element={<Dashboard />} />
            <Route path="complaints" element={<Complaints />} />
            <Route path="complaints/:id" element={<ComplaintDetail />} />
            <Route path="tasks" element={<Tasks />} />
            <Route path="overdue" element={<Overdue />} />
            <Route path="departments" element={<Departments />} />
            <Route path="agents" element={<Agents />} />
            <Route path="notifications" element={<Notifications />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  )
}
