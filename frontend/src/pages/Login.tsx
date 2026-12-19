import { Landmark, Loader2, LogIn } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { ErrorBox } from '../components/ui'
import { errorMessage } from '../lib/api'
import { useAuth } from '../lib/auth'
import { homePath } from '../lib/format'

const DEMO = [
  ['State administrator', 'admin@grievance.gov.in', 'Admin@123'],
  ['Kakinada lead (Commissioner)', 'lead.kakinada@grievance.gov.in', 'Password@123'],
  ['Kakinada Electricity officer (KKD-EL)', 'el.kakinada@grievance.gov.in', 'Password@123'],
  ['Kakinada Electricity supervisor', 'sup.el.kakinada@grievance.gov.in', 'Password@123'],
  ['Kakinada Electricity field staff', 'field1.el.kakinada@grievance.gov.in', 'Password@123'],
  ['Kakinada Water officer (KKD-WS)', 'ws.kakinada@grievance.gov.in', 'Password@123'],
  ['Kakinada Roads officer (KKD-RD)', 'rd.kakinada@grievance.gov.in', 'Password@123'],
  ['Korangi lead', 'lead.korangi@grievance.gov.in', 'Password@123'],
]

export default function Login() {
  const { user, login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  // A link someone opened before signing in wins; otherwise each role goes to its own dashboard.
  const from = (location.state as { from?: string } | null)?.from
  const target = (role: string) => (from && from !== '/app' ? from : homePath(role))

  if (user) return <Navigate to={target(user.role)} replace />

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true); setError(null)
    try {
      const u = await login(email, password)
      navigate(target(u.role), { replace: true })
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-full items-center justify-center bg-gradient-to-br from-blue-50 to-slate-100 p-4">
      <div className="w-full max-w-md">
        <Link to="/" className="mb-6 flex items-center justify-center gap-2.5">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-blue-600 text-white"><Landmark className="h-5 w-5" /></div>
          <div className="text-lg font-semibold text-slate-900">Grievance Portal</div>
        </Link>
        <form onSubmit={submit} className="card space-y-4 p-6">
          <div>
            <h1 className="text-lg font-semibold">Government staff sign in</h1>
            <p className="text-sm text-slate-500">One sign-in for every department and office. You are taken to your own dashboard.</p>
          </div>
          <div>
            <label className="label" htmlFor="email">Email</label>
            <input id="email" type="email" className="input" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </div>
          <div>
            <label className="label" htmlFor="pw">Password</label>
            <input id="pw" type="password" className="input" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
          </div>
          {error && <ErrorBox message={error} />}
          <button className="btn-primary w-full py-2.5" disabled={busy}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <LogIn className="h-4 w-4" />} Sign in</button>
        </form>
        {import.meta.env.DEV && (
          <div className="card mt-4 p-4 text-sm">
            <div className="mb-2 font-medium text-slate-700">Sample accounts (seed data, development only)</div>
            <ul className="space-y-1">
              {DEMO.map(([label, e, p]) => (
                <li key={e}>
                  <button type="button" className="text-left text-blue-700 hover:underline" onClick={() => { setEmail(e); setPassword(p) }}>{label}</button>
                  <span className="ml-1 text-xs text-slate-400">{e}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </div>
  )
}
