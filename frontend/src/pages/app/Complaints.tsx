import { ChevronLeft, ChevronRight, Search } from 'lucide-react'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { CategoryBadge, EmptyState, ErrorBox, PageHeader, PriorityBadge, Spinner, StatusBadge } from '../../components/ui'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { CATEGORY_LABELS, STATUS_LABELS, dueLabel, timeAgo } from '../../lib/format'
import type { ComplaintSummary, Jurisdiction } from '../../lib/types'
import { useApi } from '../../lib/useApi'

const STATUSES = ['open', 'under_review', 'assigned', 'in_progress', 'pending_closure', 'closed', 'rejected', 'duplicate']
const CLOSED = ['closed', 'rejected', 'duplicate']

export default function Complaints() {
  const { user } = useAuth()
  const [params, setParams] = useSearchParams()
  const [q, setQ] = useState(params.get('q') ?? '')
  const filters = {
    status: params.get('status') ?? '', category: params.get('category') ?? '', priority: params.get('priority') ?? '',
    jurisdiction_id: params.get('jurisdiction_id') ?? '', overdue: params.get('overdue') === 'true', q: params.get('q') ?? '',
    page: Number(params.get('page') ?? 1),
  }
  const list = useApi(() => api.get<{ items: ComplaintSummary[]; total: number; page_size: number }>('/api/complaints', { ...filters, page_size: 20 }),
    [params.toString()])
  const jurisdictions = useApi(() => user?.role === 'super_admin' ? api.get<Jurisdiction[]>('/api/jurisdictions') : Promise.resolve([]), [])

  const set = (key: string, value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value); else next.delete(key)
    if (key !== 'page') next.delete('page')
    setParams(next)
  }
  const pages = list.data ? Math.max(1, Math.ceil(list.data.total / list.data.page_size)) : 1

  return (
    <div>
      <PageHeader title="Complaints" subtitle={list.data ? `${list.data.total} complaint(s)` : undefined} />
      <div className="card mb-4 grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-6">
        <form className="relative lg:col-span-2" onSubmit={(e) => { e.preventDefault(); set('q', q.trim()) }}>
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input className="input pl-9" placeholder="Search code, text, phone, address" value={q} onChange={(e) => setQ(e.target.value)} />
        </form>
        <select className="input" value={filters.status} onChange={(e) => set('status', e.target.value)}>
          <option value="">All statuses</option>
          {STATUSES.map((s) => <option key={s} value={s}>{s === 'open' ? 'All open' : STATUS_LABELS[s]}</option>)}
        </select>
        <select className="input" value={filters.category} onChange={(e) => set('category', e.target.value)}>
          <option value="">All categories</option>
          {Object.entries(CATEGORY_LABELS).filter(([k]) => k !== 'unclassified').map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <select className="input" value={filters.priority} onChange={(e) => set('priority', e.target.value)}>
          <option value="">All priorities</option>
          {['critical', 'high', 'medium', 'low'].map((p) => <option key={p} value={p}>{p}</option>)}
        </select>
        {user?.role === 'super_admin' ? (
          <select className="input" value={filters.jurisdiction_id} onChange={(e) => set('jurisdiction_id', e.target.value)}>
            <option value="">All jurisdictions</option>
            {jurisdictions.data?.map((j) => <option key={j.id} value={j.id}>{j.name}</option>)}
          </select>
        ) : (
          <label className="flex items-center gap-2 text-sm text-slate-600">
            <input type="checkbox" checked={filters.overdue} onChange={(e) => set('overdue', e.target.checked ? 'true' : '')} /> Overdue only
          </label>
        )}
      </div>

      {list.error && <ErrorBox message={list.error} onRetry={() => list.reload()} />}
      <div className="card overflow-hidden">
        {list.loading ? <Spinner /> : !list.data?.items.length ? <EmptyState title="No complaints match these filters" /> : (
          <div className="overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead className="table-head">
                <tr>
                  <th className="px-4 py-3">Complaint</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3">Priority</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Department</th>
                  <th className="px-4 py-3">SLA</th>
                  <th className="px-4 py-3">Filed</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {list.data.items.map((c) => {
                  const due = dueLabel(c.sla_due_at, CLOSED.includes(c.status))
                  return (
                    <tr key={c.id} className="hover:bg-slate-50">
                      <td className="px-4 py-3">
                        <Link to={`/app/complaints/${c.id}`} className="flex items-center gap-3">
                          {c.thumbnail ? <img src={c.thumbnail} alt="" className="h-10 w-10 shrink-0 rounded-md object-cover" /> : <div className="h-10 w-10 shrink-0 rounded-md bg-slate-100" />}
                          <div className="min-w-0">
                            <div className="max-w-xs truncate font-medium text-slate-800 hover:text-blue-700">{c.title || 'Untitled complaint'}</div>
                            <div className="font-mono text-xs text-slate-500">{c.tracking_code}{c.duplicate_count > 0 && <span className="ml-2 rounded bg-blue-50 px-1 text-blue-700">+{c.duplicate_count} reports</span>}</div>
                          </div>
                        </Link>
                      </td>
                      <td className="px-4 py-3"><CategoryBadge category={c.category} /></td>
                      <td className="px-4 py-3"><PriorityBadge priority={c.priority} /></td>
                      <td className="px-4 py-3"><StatusBadge status={c.status} /></td>
                      <td className="px-4 py-3 text-xs">
                        <div className="text-slate-700">{c.department?.name ?? '—'}</div>
                        <div className="font-mono text-slate-400">{c.department?.code}</div>
                      </td>
                      <td className={`px-4 py-3 text-xs ${due.overdue ? 'font-medium text-red-600' : 'text-slate-500'}`}>{CLOSED.includes(c.status) ? '—' : due.text}</td>
                      <td className="px-4 py-3 text-xs text-slate-500">{timeAgo(c.created_at)}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
        {list.data && pages > 1 && (
          <div className="flex items-center justify-between border-t border-slate-100 px-4 py-3 text-sm">
            <span className="text-slate-500">Page {filters.page} of {pages}</span>
            <div className="flex gap-2">
              <button className="btn-secondary py-1" disabled={filters.page <= 1} onClick={() => set('page', String(filters.page - 1))}><ChevronLeft className="h-4 w-4" /></button>
              <button className="btn-secondary py-1" disabled={filters.page >= pages} onClick={() => set('page', String(filters.page + 1))}><ChevronRight className="h-4 w-4" /></button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
