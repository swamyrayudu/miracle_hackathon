import { Landmark } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link, NavLink } from 'react-router-dom'

export default function PublicShell({ children }: { children: ReactNode }) {
  const link = ({ isActive }: { isActive: boolean }) =>
    `rounded-lg px-3 py-1.5 text-sm font-medium ${isActive ? 'bg-blue-50 text-blue-700' : 'text-slate-600 hover:text-slate-900'}`
  return (
    <div className="flex min-h-full flex-col">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl items-center gap-3 px-4 py-3">
          <Link to="/" className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-600 text-white"><Landmark className="h-5 w-5" /></div>
            <div className="leading-tight">
              <div className="text-sm font-semibold text-slate-900">Citizen Grievance Portal</div>
              <div className="text-xs text-slate-500">Report · Track · Resolve</div>
            </div>
          </Link>
          <nav className="ml-auto flex items-center gap-1">
            <NavLink to="/report" className={link}>Report issue</NavLink>
            <NavLink to="/track" className={link}>Track</NavLink>
            {/* Officials' sign-in is hidden from the public site for now; staff open /login directly. */}
          </nav>
        </div>
      </header>
      <main className="flex-1">{children}</main>
      <footer className="border-t border-slate-200 bg-white py-4 text-center text-xs text-slate-400">
        AI-assisted grievance redressal prototype · AI recommendations are reviewed by officials before action
      </footer>
    </div>
  )
}
