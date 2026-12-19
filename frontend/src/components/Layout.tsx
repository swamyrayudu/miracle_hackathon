import {
  AlarmClock, Bell, Bot, Building2, ClipboardCheck, ClipboardList, FileWarning, Gauge, Landmark, LayoutDashboard, LogOut,
  MapPinned, Menu, UserCog, X,
} from 'lucide-react'
import { Suspense, useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { ROLE_LABELS, homePath } from '../lib/format'
import type { Role } from '../lib/types'
import { Spinner } from './ui'

const ALL: Role[] = ['super_admin', 'jurisdiction_lead', 'department_officer', 'supervisor', 'field_staff']
const OVERSIGHT: Role[] = ['super_admin', 'jurisdiction_lead']
const DEPT: Role[] = ['department_officer', 'supervisor']
const NAV: { to: string; label: string; icon: typeof Bell; end?: boolean; roles: Role[] }[] = [
  { to: '/app', label: 'Dashboard', icon: LayoutDashboard, end: true, roles: OVERSIGHT },
  { to: '/app/department', label: 'Department dashboard', icon: Gauge, roles: DEPT },
  { to: '/app/my-tasks', label: 'My tasks', icon: ClipboardCheck, roles: ['field_staff', 'department_officer'] },
  { to: '/app/complaints', label: 'Complaints', icon: FileWarning, roles: [...OVERSIGHT, ...DEPT] },
  { to: '/app/tasks', label: 'Department Tasks', icon: ClipboardList, roles: [...OVERSIGHT, ...DEPT] },
  { to: '/app/overdue', label: 'SLA & Overdue', icon: AlarmClock, roles: [...OVERSIGHT, ...DEPT] },
  { to: '/app/departments', label: 'Departments', icon: Building2, roles: OVERSIGHT },
  { to: '/app/locations', label: 'Locations & Offices', icon: MapPinned, roles: ['super_admin'] },
  { to: '/app/users', label: 'Users & Access', icon: UserCog, roles: ['super_admin'] },
  { to: '/app/agents', label: 'AI Agents', icon: Bot, roles: OVERSIGHT },
  { to: '/app/notifications', label: 'Notifications', icon: Bell, roles: ALL },
]

export default function Layout() {
  const { user, logout } = useAuth()
  const [open, setOpen] = useState(false)
  const [unread, setUnread] = useState(0)
  const location = useLocation()

  useEffect(() => setOpen(false), [location.pathname])
  useEffect(() => {
    let alive = true
    const load = () => api.get<{ unread: number }>('/api/notifications', { unread: true })
      .then((r) => alive && setUnread(r.unread)).catch(() => undefined)
    load()
    const t = setInterval(load, 30000)
    return () => { alive = false; clearInterval(t) }
  }, [location.pathname])

  const scope = user?.office?.name ?? user?.department?.name ?? (user?.jurisdiction ? `${user.jurisdiction.name} ${user.jurisdiction.body_type}` : 'All jurisdictions')

  const sidebar = (
    <div className="flex h-full flex-col">
      <Link to={homePath(user?.role)} className="flex items-center gap-3 border-b border-slate-100 px-5 py-4">
        <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-600 text-white"><Landmark className="h-5 w-5" /></div>
        <div>
          <div className="text-sm font-semibold leading-tight text-slate-900">Grievance Portal</div>
          <div className="text-xs text-slate-500">Officials</div>
        </div>
      </Link>
      <div className="mx-3 mt-3 rounded-lg bg-blue-50 px-3 py-2 text-xs text-blue-800">
        <div className="font-semibold">{ROLE_LABELS[user?.role ?? '']}</div>
        <div className="truncate">{scope}</div>
        {user?.department && <div className="font-mono text-[11px] text-blue-600">{user.department.code}</div>}
      </div>
      <nav className="mt-3 flex-1 space-y-1 px-3">
        {NAV.filter((n) => user && n.roles.includes(user.role)).map(({ to, label, icon: Icon, end }) => (
          <NavLink key={to} to={to} end={end}
            className={({ isActive }) => `flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition ${
              isActive ? 'bg-blue-600 text-white shadow-sm' : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'}`}>
            <Icon className="h-4 w-4" />
            <span className="flex-1">{label}</span>
            {label === 'Notifications' && unread > 0 && (
              <span className="rounded-full bg-red-500 px-1.5 text-[11px] font-semibold text-white">{unread > 99 ? '99+' : unread}</span>
            )}
          </NavLink>
        ))}
      </nav>
      <div className="border-t border-slate-100 p-3">
        <div className="mb-2 px-2">
          <div className="truncate text-sm font-medium text-slate-800">{user?.full_name}</div>
          <div className="truncate text-xs text-slate-500">{user?.email}</div>
        </div>
        <button onClick={logout} className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm text-slate-600 hover:bg-slate-100">
          <LogOut className="h-4 w-4" /> Sign out
        </button>
      </div>
    </div>
  )

  return (
    <div className="flex min-h-full">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 border-r border-slate-200 bg-white lg:block">{sidebar}</aside>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-slate-900/40" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-64 bg-white shadow-xl">{sidebar}</aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col lg:pl-64">
        <header className="sticky top-0 z-20 flex items-center gap-3 border-b border-slate-200 bg-white/90 px-4 py-3 backdrop-blur lg:hidden">
          <button onClick={() => setOpen(!open)} aria-label="Menu">{open ? <X /> : <Menu />}</button>
          <span className="font-semibold">Grievance Portal</span>
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 p-4 sm:p-6 lg:p-8">
          <Suspense fallback={<Spinner />}><Outlet /></Suspense>
        </main>
      </div>
    </div>
  )
}
