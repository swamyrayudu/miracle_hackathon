import { AlarmClock, Loader2, Play, TriangleAlert } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { EmptyState, ErrorBox, PageHeader, PriorityBadge, Spinner, StatCard, StatusBadge } from '../../components/ui'
import { api, errorMessage } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { dueLabel, fmtDate, timeAgo } from '../../lib/format'
import type { AgentRun, ComplaintSummary, SLARecord } from '../../lib/types'
import { useApi } from '../../lib/useApi'

interface Row extends SLARecord { complaint: ComplaintSummary; task: { id: number; title: string; status: string; department: string } | null }

export default function Overdue() {
  const { user } = useAuth()
  const [filter, setFilter] = useState('')
  const data = useApi(() => api.get<{ records: Row[]; last_run: AgentRun | null }>('/api/sla', { status: filter }), [filter])
  const [running, setRunning] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const run = async () => {
    setRunning(true); setError(null)
    try { await api.post('/api/sla/run'); await data.reload(true) } catch (e) { setError(errorMessage(e)) } finally { setRunning(false) }
  }
  const records = data.data?.records ?? []
  const breached = records.filter((r) => r.status === 'breached')

  return (
    <div>
      <PageHeader title="SLA monitoring & overdue" subtitle={data.data?.last_run ? `SLA Monitoring Agent last ran ${timeAgo(data.data.last_run.created_at)}` : 'The SLA Monitoring Agent runs automatically every 15 minutes'}
        actions={user?.role !== 'department_officer' && <button className="btn-primary" onClick={run} disabled={running}>{running ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />} Run SLA check now</button>} />
      {error && <div className="mb-4"><ErrorBox message={error} /></div>}
      <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatCard label="Overdue" value={breached.length} icon={<AlarmClock className="h-5 w-5" />} tone="red" />
        <StatCard label="At risk" value={records.filter((r) => r.status === 'at_risk').length} icon={<TriangleAlert className="h-5 w-5" />} tone="amber" />
        <StatCard label="Escalation level 2+" value={breached.filter((r) => r.escalation_level >= 2).length} icon={<AlarmClock className="h-5 w-5" />} tone="violet" />
        <StatCard label="Overdue tasks" value={breached.filter((r) => r.task).length} icon={<AlarmClock className="h-5 w-5" />} tone="slate" />
      </div>
      <div className="mb-3 flex gap-2">
        {[['', 'Overdue + at risk'], ['breached', 'Overdue'], ['at_risk', 'At risk'], ['missed', 'Finished late']].map(([k, l]) => (
          <button key={k} onClick={() => setFilter(k)} className={`rounded-full border px-3 py-1 text-sm ${filter === k ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-300 bg-white text-slate-600'}`}>{l}</button>
        ))}
      </div>
      <div className="card overflow-hidden">
        {data.loading ? <Spinner /> : data.error ? <div className="p-4"><ErrorBox message={data.error} /></div> : !records.length ? <EmptyState title="Nothing overdue" hint="All deadlines are on track." /> : (
          <div className="overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead className="table-head"><tr>
                <th className="px-4 py-3">Complaint / task</th><th className="px-4 py-3">Priority</th><th className="px-4 py-3">Deadline</th>
                <th className="px-4 py-3">SLA</th><th className="px-4 py-3">Escalation</th><th className="px-4 py-3">Agent recommendation</th>
              </tr></thead>
              <tbody className="divide-y divide-slate-100">
                {records.map((r) => (
                  <tr key={r.id} className="align-top hover:bg-slate-50">
                    <td className="px-4 py-3">
                      <Link to={`/app/complaints/${r.complaint_id}`} className="font-medium text-slate-800 hover:text-blue-700">{r.complaint.title}</Link>
                      <div className="font-mono text-xs text-slate-500">{r.complaint.tracking_code}</div>
                      <div className="text-xs text-slate-500">{r.task ? `Task: ${r.task.title} · ${r.task.department}` : `Whole complaint · ${r.complaint.department?.code ?? '—'}`}</div>
                    </td>
                    <td className="px-4 py-3"><PriorityBadge priority={r.complaint.priority} /></td>
                    <td className="px-4 py-3 text-xs"><div>{fmtDate(r.due_at)}</div><div className={r.status === 'breached' ? 'font-medium text-red-600' : 'text-slate-500'}>{dueLabel(r.due_at).text}</div></td>
                    <td className="px-4 py-3"><StatusBadge status={r.status} /></td>
                    <td className="px-4 py-3">{r.escalation_level > 0 ? <span className={`rounded px-2 py-0.5 text-xs font-semibold ${r.escalation_level >= 3 ? 'bg-red-600 text-white' : r.escalation_level === 2 ? 'bg-orange-100 text-orange-800' : 'bg-yellow-100 text-yellow-800'}`}>Level {r.escalation_level}</span> : '—'}</td>
                    <td className="max-w-sm px-4 py-3 text-xs text-slate-600">{r.recommendation || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
