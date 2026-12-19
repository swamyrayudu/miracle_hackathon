import {
  AlarmClock, ArrowRight, Building2, CheckCircle2, ClipboardList, Construction, Droplets, Eye, FileWarning, Hourglass,
  Landmark, ShieldAlert, Siren, Trash2, UserX, Users, Waves, Zap,
} from 'lucide-react'
import { useState, type ComponentType } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ComplaintsMap, type MapPoint } from '../../components/MapView'
import { EmptyState, ErrorBox, PageHeader, PriorityBadge, Section, Spinner, StatCard, StatusBadge } from '../../components/ui'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { CATEGORY_COLORS, ROLE_LABELS, timeAgo } from '../../lib/format'
import type { ComplaintSummary, Department, Jurisdiction, OfficeRef } from '../../lib/types'
import { useApi } from '../../lib/useApi'

interface Theme { title: string; icon: ComponentType<{ className?: string }>; work: string }

/** Each department type gets its own heading, icon, colour and a reminder of the work it covers. */
const THEMES: Record<string, Theme> = {
  electricity: { title: 'Electricity', icon: Zap, work: 'Street lights, power cuts, fallen or live wires, transformers and meters.' },
  water: { title: 'Water Supply', icon: Droplets, work: 'Pipeline leaks, no supply, dirty water, public taps and tanks.' },
  sanitation: { title: 'Sanitation', icon: Trash2, work: 'Garbage not collected, dumping, public toilets, dead animals, mosquito breeding.' },
  roads: { title: 'Roads', icon: Construction, work: 'Potholes, damaged roads and footpaths, culverts, signboards and speed breakers.' },
  drainage: { title: 'Drainage', icon: Waves, work: 'Blocked drains, sewage overflow, open manholes and waterlogging.' },
  construction: { title: 'Town Planning', icon: Building2, work: 'Illegal or unsafe construction, encroachments and building permissions.' },
  public_services: { title: 'Public Services', icon: Landmark, work: 'Parks, markets, community halls, stray animals and other civic services.' },
}
const theme = (category: string) => THEMES[category] ?? THEMES.public_services

interface DeptDashboard {
  department: Department & { jurisdiction: Jurisdiction | null }
  office: OfficeRef | null
  offices: { id: number; name: string; routing_enabled: boolean }[]
  viewer: { role: string; office_locked: boolean }
  totals: Record<string, number | null>
  tasks: Record<string, number>
  staff: { id: number; full_name: string; role: string; designation: string; office: string | null; open_tasks: number; overdue_tasks: number; completed_30d: number }[]
  issues: { label: string; count: number }[]
  needs_tasks: (ComplaintSummary & { can_assign: boolean })[]
  overdue_list: ComplaintSummary[]
  trend: { date: string; submitted: number; closed: number }[]
  map: MapPoint[]
}

export default function DepartmentDashboard() {
  const { deptId } = useParams()
  const { user } = useAuth()
  const staffView = user?.role === 'department_officer' || user?.role === 'supervisor'
  // administrators and leads choose a department; staff always see their own
  if (!staffView && !deptId) return <DepartmentPicker />
  return <DashboardView departmentId={staffView ? undefined : Number(deptId)} />
}

function DashboardView({ departmentId }: { departmentId?: number }) {
  const { user } = useAuth()
  const [office, setOffice] = useState('')
  const d = useApi(() => api.get<DeptDashboard>('/api/dashboard/department', { department_id: departmentId, office_id: office || undefined }),
    [departmentId, office])

  if (d.loading && !d.data) return <Spinner />
  if (d.error || !d.data) return <ErrorBox message={d.error ?? 'No data'} onRetry={() => d.reload()} />
  const s = d.data
  const th = theme(s.department.category)
  const Icon = th.icon
  const color = CATEGORY_COLORS[s.department.category] ?? '#2563eb'
  const t = s.totals
  const j = s.department.jurisdiction
  const center: [number, number] | undefined = j && j.center_lat !== null && j.center_lng !== null ? [j.center_lat, j.center_lng] : undefined
  const readOnly = user?.role === 'supervisor'
  const maxIssue = Math.max(1, ...s.issues.map((i) => i.count))

  return (
    <div className="space-y-6">
      <div className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-4 p-5" style={{ background: `linear-gradient(90deg, ${color}1f, transparent)` }}>
          <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl text-white" style={{ backgroundColor: color }}>
            <Icon className="h-6 w-6" />
          </div>
          <div className="min-w-0 flex-1">
            <h1 className="text-xl font-semibold text-slate-900">{th.title} Department Dashboard</h1>
            <p className="text-sm text-slate-600">
              {s.department.name} <span className="font-mono text-xs">({s.department.code})</span>
              {j && <> · {j.name} {j.body_type}</>}
              {s.office && <> · <span className="font-medium">{s.office.name}</span></>}
            </p>
            <p className="mt-0.5 text-xs text-slate-500">{th.work}</p>
          </div>
          {!s.viewer.office_locked && s.offices.length > 0 && (
            <select className="input w-full sm:w-64" value={office} onChange={(e) => setOffice(e.target.value)} aria-label="Office">
              <option value="">All offices</option>
              {s.offices.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
            </select>
          )}
        </div>
        {readOnly && (
          <div className="flex items-center gap-2 border-t border-slate-100 bg-slate-50 px-5 py-2 text-sm text-slate-600">
            <Eye className="h-4 w-4" /> Supervisor view: you can follow every complaint, task and team member here. Changes are made by the department officer and field staff.
          </div>
        )}
      </div>

      <div className="grid gap-4 sm:grid-cols-2 2xl:grid-cols-4">
        <StatCard label="Open complaints" value={t.open} icon={<FileWarning className="h-5 w-5" />} />
        <StatCard label="Waiting for tasks" value={t.needs_tasks} icon={<Hourglass className="h-5 w-5" />} tone="amber" hint="no work planned yet" />
        <StatCard label="Overdue (SLA)" value={t.overdue} icon={<AlarmClock className="h-5 w-5" />} tone="red" />
        <StatCard label="Critical open" value={t.critical_open} icon={<Siren className="h-5 w-5" />} tone="red" />
        <StatCard label="Open tasks" value={s.tasks.open} icon={<ClipboardList className="h-5 w-5" />} tone="blue"
          hint={`${s.tasks.in_progress} in progress · ${s.tasks.blocked} blocked`} />
        <StatCard label="Tasks with nobody on them" value={s.tasks.unassigned} icon={<UserX className="h-5 w-5" />} tone="amber" />
        <StatCard label="Awaiting closure approval" value={t.pending_closure} icon={<ShieldAlert className="h-5 w-5" />} tone="violet" />
        <StatCard label="Closed in 30 days" value={t.closed_30d} icon={<CheckCircle2 className="h-5 w-5" />} tone="green"
          hint={t.avg_resolution_hours ? `avg ${Math.round(Number(t.avg_resolution_hours))} h to close` : undefined} />
      </div>

      <div className="grid gap-6 xl:grid-cols-2">
        <Section title="Waiting for tasks" icon={<Hourglass className="h-4 w-4 text-amber-600" />}
          actions={<Link to="/app/complaints" className="text-sm text-blue-700 hover:underline">All complaints</Link>}>
          <ComplaintList items={s.needs_tasks} empty="Every open complaint has work planned."
            action={(c) => (c as { can_assign?: boolean }).can_assign ? 'Plan tasks' : 'Open'} />
        </Section>
        <Section title="Overdue" icon={<AlarmClock className="h-4 w-4 text-red-600" />}
          actions={<Link to="/app/overdue" className="text-sm text-blue-700 hover:underline">SLA & overdue</Link>}>
          <ComplaintList items={s.overdue_list} empty="Nothing is past its deadline." action={() => 'Open'} />
        </Section>
      </div>

      <Section title="Team" icon={<Users className="h-4 w-4 text-blue-600" />}
        actions={<Link to="/app/tasks" className="text-sm text-blue-700 hover:underline">All tasks</Link>}>
        {s.staff.length === 0 ? <EmptyState title="No staff accounts yet" hint="The state administrator adds them under Users & Access." /> : (
          <div className="-mx-5 overflow-x-auto">
            <table className="w-full min-w-[560px] text-sm">
              <thead className="text-left text-xs uppercase tracking-wide text-slate-500">
                <tr><th className="px-5 py-2">Name</th><th className="px-3 py-2">Role</th><th className="px-3 py-2">Office</th>
                  <th className="px-3 py-2 text-right">Open tasks</th><th className="px-3 py-2 text-right">Overdue</th><th className="px-5 py-2 text-right">Done (30 days)</th></tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {s.staff.map((m) => (
                  <tr key={m.id}>
                    <td className="px-5 py-2"><div className="font-medium text-slate-800">{m.full_name}</div><div className="text-xs text-slate-500">{m.designation}</div></td>
                    <td className="px-3 py-2 text-slate-600">{ROLE_LABELS[m.role] ?? m.role}</td>
                    <td className="px-3 py-2 text-slate-600">{m.office ?? 'Whole department'}</td>
                    <td className="px-3 py-2 text-right">{m.open_tasks}</td>
                    <td className={`px-3 py-2 text-right ${m.overdue_tasks ? 'font-semibold text-red-600' : ''}`}>{m.overdue_tasks}</td>
                    <td className="px-5 py-2 text-right">{m.completed_30d}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>

      <div className="grid gap-6 lg:grid-cols-3">
        <Section title="Complaints, last 14 days" className="lg:col-span-2">
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={s.trend.map((x) => ({ ...x, day: x.date.slice(5) }))}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                <XAxis dataKey="day" tick={{ fontSize: 11 }} interval={1} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11 }} width={28} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="submitted" name="Received" fill={color} radius={[3, 3, 0, 0]} />
                <Bar dataKey="closed" name="Closed" fill="#94a3b8" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Section>
        <Section title="Most reported problems">
          {s.issues.length === 0 ? <p className="text-sm text-slate-500">No complaints yet.</p> : (
            <ul className="space-y-3">
              {s.issues.map((i) => (
                <li key={i.label}>
                  <div className="flex justify-between text-sm"><span className="truncate text-slate-700">{i.label}</span><span className="font-medium">{i.count}</span></div>
                  <div className="mt-1 h-2 rounded-full bg-slate-100"><div className="h-2 rounded-full" style={{ width: `${(i.count / maxIssue) * 100}%`, backgroundColor: color }} /></div>
                </li>
              ))}
            </ul>
          )}
        </Section>
      </div>

      <Section title={`Open complaints on the map (${s.map.length})`}>
        <ComplaintsMap points={s.map} center={center} height={380} />
      </Section>
    </div>
  )
}

function ComplaintList({ items, empty, action }: { items: ComplaintSummary[]; empty: string; action: (c: ComplaintSummary) => string }) {
  if (!items.length) return <p className="text-sm text-slate-500">{empty}</p>
  return (
    <ul className="-my-2 divide-y divide-slate-100">
      {items.map((c) => (
        <li key={c.id} className="flex items-center gap-3 py-2.5">
          <div className="min-w-0 flex-1">
            <div className="truncate text-sm font-medium text-slate-800" title={c.title}>{c.title}</div>
            <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-500">
              <PriorityBadge priority={c.priority} />
              <StatusBadge status={c.status} />
              <span className="font-mono">{c.tracking_code}</span>
              <span>{timeAgo(c.created_at)}</span>
              {c.office && <span>{c.office.name}</span>}
            </div>
          </div>
          <Link to={`/app/complaints/${c.id}`} className="btn-secondary whitespace-nowrap py-1 text-xs">{action(c)} <ArrowRight className="h-3 w-3" /></Link>
        </li>
      ))}
    </ul>
  )
}

/** For administrators and leads: every department, opening its dashboard. */
function DepartmentPicker() {
  const navigate = useNavigate()
  const depts = useApi(() => api.get<(Department & { jurisdiction: Jurisdiction | null; stats: Record<string, number | null> })[]>('/api/departments'))
  const [category, setCategory] = useState('')
  if (depts.loading) return <Spinner />
  if (depts.error || !depts.data) return <ErrorBox message={depts.error ?? 'No data'} onRetry={() => depts.reload()} />
  const list = depts.data.filter((d) => !category || d.category === category)
  const categories = [...new Set(depts.data.map((d) => d.category))]
  return (
    <div>
      <PageHeader title="Department dashboards" subtitle="Open any department to see its complaints, tasks and team, as its staff see them." />
      <div className="mb-4 flex flex-wrap gap-2">
        <button onClick={() => setCategory('')} className={`rounded-full border px-3 py-1 text-sm ${!category ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-200 bg-white text-slate-600'}`}>All</button>
        {categories.map((c) => {
          const Icon = theme(c).icon
          return (
            <button key={c} onClick={() => setCategory(c)} className={`flex items-center gap-1.5 rounded-full border px-3 py-1 text-sm ${category === c ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-200 bg-white text-slate-600'}`}>
              <Icon className="h-3.5 w-3.5" /> {theme(c).title}
            </button>
          )
        })}
      </div>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {list.map((d) => {
          const Icon = theme(d.category).icon
          const color = CATEGORY_COLORS[d.category] ?? '#2563eb'
          return (
            <button key={d.id} onClick={() => navigate(`/app/department/${d.id}`)} className="card flex items-center gap-3 p-4 text-left transition hover:border-blue-300 hover:shadow">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg text-white" style={{ backgroundColor: color }}><Icon className="h-5 w-5" /></div>
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium text-slate-800">{d.name}</div>
                <div className="text-xs text-slate-500"><span className="font-mono">{d.code}</span>{d.jurisdiction && <> · {d.jurisdiction.name}</>}</div>
              </div>
              <div className="text-right text-xs text-slate-500">
                <div className="text-base font-semibold text-slate-800">{d.stats.complaints_open ?? 0}</div>open
              </div>
            </button>
          )
        })}
      </div>
    </div>
  )
}
