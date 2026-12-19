import { CheckCircle2, KeyRound, Loader2, Pencil, Plus, Search, ShieldOff, UserCheck, UserPlus } from 'lucide-react'
import { useMemo, useState, type ReactNode } from 'react'
import { EmptyState, ErrorBox, Modal, PageHeader, Spinner } from '../../components/ui'
import { api, errorMessage } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { ROLE_HELP, ROLE_LABELS, fmtDate } from '../../lib/format'
import type { Role, User } from '../../lib/types'
import { useApi } from '../../lib/useApi'

interface Account extends User { is_active: boolean; last_login_at: string | null; created_at: string }
interface Place { id: number; name: string; code: string; body_type: string; parent_id: number | null; level: string }
interface Options {
  jurisdictions: Place[]
  departments: { id: number; name: string; code: string; category: string; jurisdiction_id: number }[]
  offices: { id: number; name: string; department_id: number }[]
}

const ROLES: Role[] = ['department_officer', 'supervisor', 'field_staff', 'jurisdiction_lead', 'super_admin']
const DEPT_ROLES: Role[] = ['department_officer', 'supervisor', 'field_staff']

/** Make an easy-to-read starting password: letters and numbers, no look-alike characters. */
function newPassword() {
  const letters = 'abcdefghjkmnpqrstuvwxyz'
  const pick = (set: string, n: number) => Array.from(crypto.getRandomValues(new Uint32Array(n)), (x) => set[x % set.length]).join('')
  return `${pick('ABCDEFGHJKLMNPQRSTUVWXYZ', 1)}${pick(letters, 5)}@${pick('23456789', 4)}`
}

export default function Users() {
  const [role, setRole] = useState('')
  const [q, setQ] = useState('')
  const [active, setActive] = useState('true')
  const users = useApi(() => api.get<Account[]>('/api/admin/users', { role, q: q.trim() || undefined, active: active || undefined }), [role, q, active])
  const options = useApi(() => api.get<Options>('/api/admin/users/options'))
  const [editing, setEditing] = useState<Account | 'new' | null>(null)
  const [password, setPassword] = useState<Account | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  return (
    <div>
      <PageHeader title="Users & Access" subtitle="Create sign-in accounts for government staff and decide what each person sees."
        actions={<button className="btn-primary" onClick={() => setEditing('new')} disabled={!options.data}><UserPlus className="h-4 w-4" /> Add user</button>} />

      {notice && (
        <div className="mb-4 flex items-start gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" /><div className="flex-1">{notice}</div>
          <button className="text-emerald-700 hover:underline" onClick={() => setNotice(null)}>Dismiss</button>
        </div>
      )}

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
          <input className="input w-64 pl-8" placeholder="Search name, email or post" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <select className="input w-auto" value={role} onChange={(e) => setRole(e.target.value)}>
          <option value="">All roles</option>
          {ROLES.map((r) => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}
        </select>
        <select className="input w-auto" value={active} onChange={(e) => setActive(e.target.value)}>
          <option value="true">Active accounts</option>
          <option value="false">Disabled accounts</option>
          <option value="">All accounts</option>
        </select>
        {users.data && <span className="ml-auto text-sm text-slate-500">{users.data.length} account{users.data.length === 1 ? '' : 's'}</span>}
      </div>

      {(users.error || options.error) && <ErrorBox message={(users.error ?? options.error)!} onRetry={() => { users.reload(); options.reload() }} />}
      {users.loading ? <Spinner /> : !users.data?.length ? <div className="card"><EmptyState title="No accounts match" /></div> : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-[820px] text-sm">
            <thead className="border-b border-slate-100 text-left text-xs uppercase tracking-wide text-slate-500">
              <tr><th className="px-4 py-3">Name</th><th className="px-3 py-3">Role</th><th className="px-3 py-3">Place</th>
                <th className="px-3 py-3">Department / office</th><th className="px-3 py-3">Last sign-in</th><th className="px-4 py-3" /></tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {users.data.map((u) => (
                <tr key={u.id} className={u.is_active ? '' : 'bg-slate-50 text-slate-400'}>
                  <td className="px-4 py-2.5">
                    <div className="font-medium text-slate-800">{u.full_name}{!u.is_active && <span className="ml-2 rounded bg-slate-200 px-1.5 text-[11px] text-slate-600">disabled</span>}</div>
                    <div className="text-xs text-slate-500">{u.email}{u.designation && ` · ${u.designation}`}</div>
                  </td>
                  <td className="px-3 py-2.5"><RolePill role={u.role} /></td>
                  <td className="px-3 py-2.5 text-slate-600">{u.jurisdiction ? `${u.jurisdiction.name} ${u.jurisdiction.body_type}` : u.role === 'super_admin' ? 'All districts' : '—'}</td>
                  <td className="px-3 py-2.5 text-slate-600">
                    {u.department ? <><span className="font-mono text-xs">{u.department.code}</span> {u.department.name}</> : '—'}
                    {u.office && <div className="text-xs text-slate-500">{u.office.name}</div>}
                    {u.department && !u.office && DEPT_ROLES.includes(u.role) && <div className="text-xs text-slate-400">Whole department</div>}
                  </td>
                  <td className="px-3 py-2.5 text-xs text-slate-500">{u.last_login_at ? fmtDate(u.last_login_at) : 'Never'}</td>
                  <td className="whitespace-nowrap px-4 py-2.5 text-right">
                    <button className="btn-secondary py-1 text-xs" onClick={() => setEditing(u)}><Pencil className="h-3.5 w-3.5" /> Edit</button>
                    <button className="btn-secondary ml-2 py-1 text-xs" onClick={() => setPassword(u)}><KeyRound className="h-3.5 w-3.5" /> Password</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {editing && options.data && (
        <UserForm account={editing === 'new' ? null : editing} options={options.data} onClose={() => setEditing(null)}
          onSaved={(msg) => { setEditing(null); setNotice(msg); users.reload(true) }} />
      )}
      {password && <PasswordForm account={password} onClose={() => setPassword(null)}
        onSaved={(msg) => { setPassword(null); setNotice(msg) }} />}
    </div>
  )
}

function RolePill({ role }: { role: string }) {
  const tone: Record<string, string> = {
    super_admin: 'bg-slate-800 text-white', jurisdiction_lead: 'bg-violet-100 text-violet-800', department_officer: 'bg-blue-100 text-blue-800',
    supervisor: 'bg-cyan-100 text-cyan-800', field_staff: 'bg-emerald-100 text-emerald-800',
  }
  return <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${tone[role] ?? 'bg-slate-100'}`}>{ROLE_LABELS[role] ?? role}</span>
}

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <div>
      <label className="label">{label}</label>
      {children}
      {hint && <p className="mt-1 text-xs text-slate-500">{hint}</p>}
    </div>
  )
}

function UserForm({ account, options, onClose, onSaved }: {
  account: Account | null; options: Options; onClose: () => void; onSaved: (message: string) => void
}) {
  const { user: me } = useAuth()
  const byId = useMemo(() => new Map(options.jurisdictions.map((j) => [j.id, j])), [options])
  // split the stored place into district + local body / mandal for the two dropdowns
  const start = account?.jurisdiction_id ? byId.get(account.jurisdiction_id) : undefined
  const startDistrict = start ? (start.level === 'district' ? start.id : start.parent_id ?? start.id) : 0
  const startLocal = start && start.level !== 'district' ? start.id : 0

  const [f, setF] = useState({
    full_name: account?.full_name ?? '', email: account?.email ?? '', phone: account?.phone ?? '',
    designation: account?.designation ?? '', role: (account?.role ?? 'department_officer') as Role,
    district: startDistrict, local: startLocal, department_id: account?.department_id ?? 0, office_id: account?.office_id ?? 0,
    password: account ? '' : newPassword(), is_active: account?.is_active ?? true,
  })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const set = (patch: Partial<typeof f>) => setF((x) => ({ ...x, ...patch }))

  const districts = options.jurisdictions.filter((j) => j.level === 'district' || j.parent_id === null)
  const locals = options.jurisdictions.filter((j) => j.parent_id === f.district && j.id !== f.district)
  const place = f.local || f.district
  // departments of the chosen local body or mandal, and of the district above it
  const chain = new Set<number>()
  for (let j = place ? byId.get(place) : undefined, n = 0; j && n < 5; j = j.parent_id ? byId.get(j.parent_id) : undefined, n++) chain.add(j.id)
  const departments = options.departments.filter((d) => chain.has(d.jurisdiction_id))
  const offices = options.offices.filter((o) => o.department_id === f.department_id)
  const deptRole = DEPT_ROLES.includes(f.role)
  const self = account?.id === me?.id

  const submit = async () => {
    setError(null)
    if (f.role !== 'super_admin' && !place) return setError('Choose the district (and municipality or mandal) this person works for')
    if (deptRole && !f.department_id) return setError('Choose the department')
    const body = {
      full_name: f.full_name.trim(), email: f.email.trim(), phone: f.phone.trim(), designation: f.designation.trim(), role: f.role,
      jurisdiction_id: f.role === 'super_admin' ? null : place || null,
      department_id: deptRole ? f.department_id || null : null,
      office_id: deptRole ? f.office_id || null : null,
    }
    setBusy(true)
    try {
      if (account) {
        await api.patch(`/api/admin/users/${account.id}`, { ...body, is_active: f.is_active })
        onSaved(`Saved ${body.full_name}.`)
      } else {
        await api.post('/api/admin/users', { ...body, password: f.password })
        onSaved(`Account created for ${body.full_name}. Sign-in: ${body.email} with password ${f.password} — share it with them privately; they can ask you to change it any time.`)
      }
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal title={account ? `Edit ${account.full_name}` : 'Add user'} onClose={onClose} wide>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Full name *"><input className="input" value={f.full_name} onChange={(e) => set({ full_name: e.target.value })} /></Field>
        <Field label="Post / designation" hint="e.g. Assistant Engineer, Lineman, Sanitary Inspector">
          <input className="input" value={f.designation} onChange={(e) => set({ designation: e.target.value })} />
        </Field>
        <Field label="Email (used to sign in) *"><input className="input" type="email" value={f.email} onChange={(e) => set({ email: e.target.value })} /></Field>
        <Field label="Mobile"><input className="input" value={f.phone} onChange={(e) => set({ phone: e.target.value })} /></Field>
      </div>

      <div className="mt-5">
        <div className="label">Role *</div>
        <div className="grid gap-2 sm:grid-cols-2">
          {ROLES.map((r) => (
            <label key={r} className={`flex cursor-pointer gap-2 rounded-lg border p-2.5 text-sm ${f.role === r ? 'border-blue-500 bg-blue-50' : 'border-slate-200'} ${self && r !== 'super_admin' ? 'opacity-50' : ''}`}>
              <input type="radio" name="role" className="mt-0.5" checked={f.role === r} disabled={self && r !== 'super_admin'} onChange={() => set({ role: r })} />
              <span><span className="font-medium text-slate-800">{ROLE_LABELS[r]}</span><span className="block text-xs text-slate-500">{ROLE_HELP[r]}</span></span>
            </label>
          ))}
        </div>
      </div>

      {f.role !== 'super_admin' && (
        <div className="mt-5 grid gap-4 sm:grid-cols-2">
          <Field label="District or city *">
            <select className="input" value={f.district} onChange={(e) => set({ district: Number(e.target.value), local: 0, department_id: 0, office_id: 0 })}>
              <option value={0}>Choose…</option>
              {districts.map((j) => <option key={j.id} value={j.id}>{j.name} {j.body_type}</option>)}
            </select>
          </Field>
          <Field label="Municipality / mandal" hint={locals.length ? 'Leave as is for the whole district' : 'Nothing recorded under this place'}>
            <select className="input" value={f.local} disabled={!locals.length} onChange={(e) => set({ local: Number(e.target.value), department_id: 0, office_id: 0 })}>
              <option value={0}>All of {byId.get(f.district)?.name ?? 'the district'}</option>
              {locals.map((j) => <option key={j.id} value={j.id}>{j.name} {j.body_type}</option>)}
            </select>
          </Field>
          {deptRole && <>
            <Field label="Department *" hint={place && !departments.length ? 'No departments here yet. Add them on Locations & Offices.' : undefined}>
              <select className="input" value={f.department_id} disabled={!place} onChange={(e) => set({ department_id: Number(e.target.value), office_id: 0 })}>
                <option value={0}>Choose…</option>
                {departments.map((d) => <option key={d.id} value={d.id}>{d.code} · {d.name}</option>)}
              </select>
            </Field>
            <Field label="Office" hint="With an office, the person sees only that office's complaints and tasks.">
              <select className="input" value={f.office_id} disabled={!offices.length} onChange={(e) => set({ office_id: Number(e.target.value) })}>
                <option value={0}>Whole department</option>
                {offices.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
              </select>
            </Field>
          </>}
        </div>
      )}

      {!account && (
        <div className="mt-5">
          <Field label="Starting password *" hint="At least 8 characters with letters and numbers. Shown once after saving so you can pass it on.">
            <div className="flex gap-2">
              <input className="input font-mono" value={f.password} onChange={(e) => set({ password: e.target.value })} />
              <button type="button" className="btn-secondary whitespace-nowrap" onClick={() => set({ password: newPassword() })}><Plus className="h-4 w-4" /> New</button>
            </div>
          </Field>
        </div>
      )}

      {account && !self && (
        <label className="mt-5 flex items-center gap-2 text-sm">
          <input type="checkbox" checked={f.is_active} onChange={(e) => set({ is_active: e.target.checked })} />
          {f.is_active ? <><UserCheck className="h-4 w-4 text-emerald-600" /> Account active — can sign in</>
            : <><ShieldOff className="h-4 w-4 text-red-600" /> Disabled — cannot sign in; open tasks go back to the department</>}
        </label>
      )}

      {error && <div className="mt-4"><ErrorBox message={error} /></div>}
      <div className="mt-5 flex justify-end gap-2">
        <button className="btn-secondary" onClick={onClose}>Cancel</button>
        <button className="btn-primary" disabled={busy || f.full_name.trim().length < 2 || !f.email.includes('@')} onClick={submit}>
          {busy && <Loader2 className="h-4 w-4 animate-spin" />}{account ? 'Save changes' : 'Create account'}
        </button>
      </div>
    </Modal>
  )
}

function PasswordForm({ account, onClose, onSaved }: { account: Account; onClose: () => void; onSaved: (message: string) => void }) {
  const [password, setPassword] = useState(newPassword())
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const save = async () => {
    setBusy(true); setError(null)
    try {
      await api.post(`/api/admin/users/${account.id}/password`, { password })
      onSaved(`New password for ${account.full_name}: ${password} — share it with them privately.`)
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal title={`Set a new password for ${account.full_name}`} onClose={onClose}>
      <p className="text-sm text-slate-600">Their old password stops working straight away.</p>
      <div className="mt-3 flex gap-2">
        <input className="input font-mono" value={password} onChange={(e) => setPassword(e.target.value)} />
        <button className="btn-secondary whitespace-nowrap" onClick={() => setPassword(newPassword())}>New</button>
      </div>
      {error && <div className="mt-3"><ErrorBox message={error} /></div>}
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn-secondary" onClick={onClose}>Cancel</button>
        <button className="btn-primary" disabled={busy || password.length < 8} onClick={save}>{busy && <Loader2 className="h-4 w-4 animate-spin" />}Set password</button>
      </div>
    </Modal>
  )
}
