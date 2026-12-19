import { lazy, Suspense, type ReactNode } from 'react'
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import Layout from './components/Layout'
import { Spinner } from './components/ui'
import { AuthProvider, useAuth } from './lib/auth'
import { homePath } from './lib/format'
import type { Role } from './lib/types'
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
const DepartmentDashboard = lazy(() => import('./pages/app/DepartmentDashboard'))
const MyTasks = lazy(() => import('./pages/app/MyTasks'))
const Users = lazy(() => import('./pages/app/Users'))
const LocationManagement = lazy(() => import('./pages/app/LocationManagement'))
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

function AdminOnly({ children }: { children: ReactNode }) {
  return <RoleOnly roles={['super_admin']}>{children}</RoleOnly>
}

/** Sends anyone else to their own home page. */
function RoleOnly({ roles, children }: { roles: Role[]; children: ReactNode }) {
  const { user } = useAuth()
  return user && roles.includes(user.role) ? <>{children}</> : <Navigate to={homePath(user?.role)} replace />
}

/** The overall dashboard for administrators and leads; department staff land on their own pages. */
function Home() {
  const { user } = useAuth()
  const home = homePath(user?.role)
  return home === '/app' ? <Dashboard /> : <Navigate to={home} replace />
}

const OVERSIGHT: Role[] = ['super_admin', 'jurisdiction_lead']
const DEPARTMENT_VIEW: Role[] = ['super_admin', 'jurisdiction_lead', 'department_officer', 'supervisor']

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
            <Route index element={<Home />} />
            <Route path="department" element={<RoleOnly roles={DEPARTMENT_VIEW}><DepartmentDashboard /></RoleOnly>} />
            <Route path="department/:deptId" element={<RoleOnly roles={OVERSIGHT}><DepartmentDashboard /></RoleOnly>} />
            <Route path="my-tasks" element={<MyTasks />} />
            <Route path="complaints" element={<RoleOnly roles={DEPARTMENT_VIEW}><Complaints /></RoleOnly>} />
            <Route path="complaints/:id" element={<ComplaintDetail />} />
            <Route path="tasks" element={<RoleOnly roles={DEPARTMENT_VIEW}><Tasks /></RoleOnly>} />
            <Route path="overdue" element={<RoleOnly roles={DEPARTMENT_VIEW}><Overdue /></RoleOnly>} />
            <Route path="departments" element={<RoleOnly roles={OVERSIGHT}><Departments /></RoleOnly>} />
            <Route path="locations" element={<AdminOnly><LocationManagement /></AdminOnly>} />
            <Route path="users" element={<AdminOnly><Users /></AdminOnly>} />
            <Route path="agents" element={<RoleOnly roles={OVERSIGHT}><Agents /></RoleOnly>} />
            <Route path="notifications" element={<Notifications />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  )
}
