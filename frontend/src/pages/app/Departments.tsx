import { Building2, Mail, Phone, UserRound } from 'lucide-react'
import { Link } from 'react-router-dom'
import { ErrorBox, PageHeader, Spinner } from '../../components/ui'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import type { Department, Jurisdiction, User } from '../../lib/types'
import { useApi } from '../../lib/useApi'

interface DeptStats extends Department {
  jurisdiction: Jurisdiction
  officers: User[]
  stats: { complaints_total: number; complaints_open: number; complaints_overdue: number; tasks_open: number; tasks_in_progress: number; tasks_overdue: number; tasks_completed: number; avg_task_hours: number | null }
}
interface JurisdictionFull extends Jurisdiction { lead: User | null; departments: Department[] }

export default function Departments() {
  const { user } = useAuth()
  const depts = useApi(() => api.get<DeptStats[]>('/api/departments'))
  const jurs = useApi(() => api.get<JurisdictionFull[]>('/api/jurisdictions'))
  if (depts.loading || jurs.loading) return <Spinner />
  if (depts.error) return <ErrorBox message={depts.error} onRetry={() => depts.reload()} />

  const groups = (jurs.data ?? []).map((j) => ({ j, items: (depts.data ?? []).filter((d) => d.jurisdiction_id === j.id) })).filter((g) => g.items.length)

  return (
    <div>
      <PageHeader title="Departments" subtitle={user?.role === 'super_admin' ? 'All local bodies and their departments' : 'Department workload and contacts'} />
      <div className="space-y-8">
        {groups.map(({ j, items }) => (
          <div key={j.id}>
            <div className="mb-3 flex flex-wrap items-end justify-between gap-2">
              <div>
                <h2 className="text-lg font-semibold text-slate-900">{j.name} <span className="text-sm font-normal text-slate-500">{j.body_type} · {j.code}</span></h2>
                {j.lead && <p className="text-sm text-slate-500">Lead: {j.lead.full_name} — {j.lead.designation}</p>}
              </div>
              {user?.role === 'super_admin' && <Link to={`/app/complaints?jurisdiction_id=${j.id}`} className="text-sm text-blue-600 hover:underline">View complaints</Link>}
            </div>
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {items.map((d) => (
                <div key={d.id} className="card p-4">
                  <div className="flex items-start gap-3">
                    <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-blue-50 text-blue-600"><Building2 className="h-5 w-5" /></div>
                    <div className="min-w-0 flex-1">
                      <div className="font-medium text-slate-900">{d.name}</div>
                      <div className="font-mono text-xs text-blue-700">{d.code}</div>
                    </div>
                    <Link to={`/app/department/${d.id}`} className="whitespace-nowrap text-sm text-blue-600 hover:underline">Dashboard</Link>
                  </div>
                  <div className="mt-4 grid grid-cols-3 gap-2 text-center">
                    <Stat label="Open complaints" value={d.stats.complaints_open} />
                    <Stat label="Open tasks" value={d.stats.tasks_open} />
                    <Stat label="Overdue tasks" value={d.stats.tasks_overdue} danger={d.stats.tasks_overdue > 0} />
                  </div>
                  <div className="mt-3 text-xs text-slate-500">
                    {d.stats.tasks_completed} tasks completed{d.stats.avg_task_hours ? ` · avg ${d.stats.avg_task_hours} h per task` : ''}
                  </div>
                  <div className="mt-3 space-y-1 border-t border-slate-100 pt-3 text-xs text-slate-600">
                    <div className="flex items-center gap-1.5"><UserRound className="h-3.5 w-3.5" /> {d.head_name || '—'} (head)</div>
                    {d.contact_phone && <div className="flex items-center gap-1.5"><Phone className="h-3.5 w-3.5" /> {d.contact_phone}</div>}
                    {d.contact_email && <div className="flex items-center gap-1.5"><Mail className="h-3.5 w-3.5" /> {d.contact_email}</div>}
                    <div className="text-slate-400">{d.officers.length} officer login(s)</div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

function Stat({ label, value, danger }: { label: string; value: number; danger?: boolean }) {
  return (
    <div className="rounded-lg bg-slate-50 py-2">
      <div className={`text-lg font-semibold ${danger ? 'text-red-600' : 'text-slate-900'}`}>{value}</div>
      <div className="text-[11px] text-slate-500">{label}</div>
    </div>
  )
}
