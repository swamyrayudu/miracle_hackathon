import { AlarmClock, Bot, CheckCircle2, ClipboardList, FileWarning, Hourglass, ShieldAlert, Siren } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ComplaintsMap, type MapPoint } from '../../components/MapView'
import { ErrorBox, PageHeader, PriorityBadge, Section, Spinner, StatCard } from '../../components/ui'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { CHART_COLORS, PRIORITY_COLORS, STATUS_LABELS, timeAgo } from '../../lib/format'
import type { ComplaintSummary } from '../../lib/types'
import { useApi } from '../../lib/useApi'

interface Stats {
  totals: Record<string, number | null>
  by_status: { status: string; count: number }[]
  by_category: { category: string; label: string; count: number }[]
  by_priority: { priority: string; count: number }[]
  by_department: { department_id: number | null; name: string; code: string; total: number; open: number; overdue: number; closed: number }[]
  by_jurisdiction: { jurisdiction_id: number | null; name: string; total: number; open: number; overdue: number; closed: number }[]
  trend: { date: string; submitted: number; closed: number }[]
}

export default function Dashboard() {
  const { user } = useAuth()
  const stats = useApi(() => api.get<Stats>('/api/dashboard/stats'))
  const review = useApi(() => api.get<{ items: ComplaintSummary[] }>('/api/complaints', { status: 'under_review', page_size: 6 }))
  const map = useApi(() => api.get<MapPoint[]>('/api/complaints/map'))

  if (stats.loading) return <Spinner />
  if (stats.error || !stats.data) return <ErrorBox message={stats.error ?? 'No data'} onRetry={() => stats.reload()} />
  const s = stats.data
  const t = s.totals
  const j = user?.jurisdiction
  const center: [number, number] | undefined = j && j.center_lat !== null && j.center_lng !== null ? [j.center_lat, j.center_lng] : undefined
  const scopeName = user?.department?.name ?? user?.jurisdiction?.name ?? 'All jurisdictions'

  return (
    <div className="space-y-6">
      <PageHeader title="Dashboard" subtitle={`Overview for ${scopeName}`}
        actions={<Link to="/app/complaints?status=under_review" className="btn-primary"><FileWarning className="h-4 w-4" /> Review queue ({t.under_review ?? 0})</Link>} />

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatCard label="Total complaints" value={t.total} icon={<FileWarning className="h-5 w-5" />} />
        <StatCard label="Open" value={t.open} icon={<Hourglass className="h-5 w-5" />} tone="amber" />
        <StatCard label="Overdue (SLA)" value={t.overdue} icon={<AlarmClock className="h-5 w-5" />} tone="red" />
        <StatCard label="Closed" value={t.closed} icon={<CheckCircle2 className="h-5 w-5" />} tone="green"
          hint={t.avg_resolution_hours ? `avg ${Math.round(Number(t.avg_resolution_hours))} h to close` : undefined} />
        <StatCard label="Critical open" value={t.critical_open} icon={<Siren className="h-5 w-5" />} tone="red" />
        <StatCard label="Awaiting closure approval" value={t.pending_closure} icon={<ShieldAlert className="h-5 w-5" />} tone="violet" />
        <StatCard label="Open department tasks" value={t.open_tasks} icon={<ClipboardList className="h-5 w-5" />} tone="blue" hint={`${t.overdue_tasks ?? 0} overdue`} />
        <StatCard label="Analysed by AI agents" value={t.ai_analyzed} icon={<Bot className="h-5 w-5" />} tone="slate" />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Section title="Complaints over the last 30 days" className="lg:col-span-2">
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={s.trend.map((d) => ({ ...d, day: d.date.slice(5) }))}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="day" tick={{ fontSize: 11 }} interval={4} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11 }} width={28} />
                <Tooltip />
                <Legend />
                <Line type="monotone" dataKey="submitted" name="Submitted" stroke="#2563eb" strokeWidth={2} dot={false} />
                <Line type="monotone" dataKey="closed" name="Closed" stroke="#16a34a" strokeWidth={2} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Section>
        <Section title="By category">
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={s.by_category} dataKey="count" nameKey="label" innerRadius={50} outerRadius={85} paddingAngle={2}>
                  {s.by_category.map((_, i) => <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />)}
                </Pie>
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 12 }} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </Section>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Section title="By status">
          <div className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={s.by_status.map((x) => ({ ...x, label: STATUS_LABELS[x.status] ?? x.status }))} layout="vertical" margin={{ left: 20 }}>
                <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11 }} />
                <YAxis type="category" dataKey="label" tick={{ fontSize: 11 }} width={100} />
                <Tooltip />
                <Bar dataKey="count" name="Complaints" fill="#2563eb" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Section>
        <Section title="By priority">
          <div className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={s.by_priority}>
                <XAxis dataKey="priority" tick={{ fontSize: 11 }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11 }} width={28} />
                <Tooltip />
                <Bar dataKey="count" name="Complaints" radius={[4, 4, 0, 0]}>
                  {s.by_priority.map((p) => <Cell key={p.priority} fill={PRIORITY_COLORS[p.priority]} />)}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Section>
        <Section title={user?.role === 'super_admin' ? 'By jurisdiction' : 'By department'}>
          <div className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={(user?.role === 'super_admin' ? s.by_jurisdiction : s.by_department).map((d) => ({ ...d, label: 'code' in d ? d.code : d.name }))}>
                <XAxis dataKey="label" tick={{ fontSize: 10 }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11 }} width={28} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="open" name="Open" stackId="a" fill="#2563eb" />
                <Bar dataKey="overdue" name="Overdue" fill="#dc2626" />
                <Bar dataKey="closed" name="Closed" stackId="a" fill="#16a34a" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Section>
      </div>

      <div className="grid gap-6 lg:grid-cols-5">
        <Section title="Complaint map" className="lg:col-span-3">
          {map.data ? <ComplaintsMap points={map.data} center={center} /> : <Spinner />}
          <div className="mt-2 flex flex-wrap gap-3 text-xs text-slate-500">
            {Object.entries(PRIORITY_COLORS).map(([k, c]) => <span key={k} className="flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-full" style={{ background: c }} />{k}</span>)}
            <span>faded = closed</span>
          </div>
        </Section>
        <Section title="Waiting for review" className="lg:col-span-2"
          actions={<Link to="/app/complaints?status=under_review" className="text-sm text-blue-600 hover:underline">View all</Link>}>
          {review.data?.items.length ? (
            <ul className="divide-y divide-slate-100">
              {review.data.items.map((c) => (
                <li key={c.id}>
                  <Link to={`/app/complaints/${c.id}`} className="flex items-center gap-3 py-2.5 hover:bg-slate-50">
                    {c.thumbnail ? <img src={c.thumbnail} alt="" className="h-11 w-11 rounded-md object-cover" /> : <div className="h-11 w-11 rounded-md bg-slate-100" />}
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-sm font-medium text-slate-800">{c.title || c.tracking_code}</div>
                      <div className="text-xs text-slate-500">{c.tracking_code} · {timeAgo(c.created_at)}</div>
                    </div>
                    <PriorityBadge priority={c.priority} />
                  </Link>
                </li>
              ))}
            </ul>
          ) : <p className="py-6 text-center text-sm text-slate-500">Nothing waiting for review.</p>}
        </Section>
      </div>
    </div>
  )
}
