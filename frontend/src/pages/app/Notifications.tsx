import { Bell, CheckCheck } from 'lucide-react'
import { Link } from 'react-router-dom'
import { EmptyState, ErrorBox, PageHeader, Spinner } from '../../components/ui'
import { api } from '../../lib/api'
import { fmtDate, timeAgo } from '../../lib/format'
import type { NotificationItem } from '../../lib/types'
import { useApi } from '../../lib/useApi'

export default function Notifications() {
  const data = useApi(() => api.get<{ items: NotificationItem[]; unread: number }>('/api/notifications'))
  const markAll = async () => { await api.post('/api/notifications/read-all'); data.reload(true) }
  const markOne = async (n: NotificationItem) => { if (!n.is_read) { await api.post(`/api/notifications/${n.id}/read`); data.reload(true) } }

  return (
    <div>
      <PageHeader title="Notifications" subtitle={data.data ? `${data.data.unread} unread` : undefined}
        actions={data.data && data.data.unread > 0 && <button className="btn-secondary" onClick={markAll}><CheckCheck className="h-4 w-4" /> Mark all read</button>} />
      {data.error && <ErrorBox message={data.error} onRetry={() => data.reload()} />}
      <div className="card">
        {data.loading ? <Spinner /> : !data.data?.items.length ? <EmptyState title="No notifications" /> : (
          <ul className="divide-y divide-slate-100">
            {data.data.items.map((n) => (
              <li key={n.id} className={`flex gap-3 px-5 py-4 ${n.is_read ? '' : 'bg-blue-50/50'}`}>
                <Bell className={`mt-0.5 h-4 w-4 shrink-0 ${n.is_read ? 'text-slate-300' : 'text-blue-600'}`} />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <span className={`text-sm ${n.is_read ? 'text-slate-700' : 'font-semibold text-slate-900'}`}>{n.title}</span>
                    <span className="text-xs text-slate-400" title={fmtDate(n.created_at)}>{timeAgo(n.created_at)}</span>
                  </div>
                  <p className="mt-0.5 text-sm text-slate-600">{n.message}</p>
                  {n.complaint_id && <Link to={`/app/complaints/${n.complaint_id}`} onClick={() => markOne(n)} className="mt-1 inline-block text-xs text-blue-700 hover:underline">Open complaint</Link>}
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}
