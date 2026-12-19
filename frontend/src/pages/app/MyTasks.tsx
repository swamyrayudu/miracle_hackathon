import { MapPin, Navigation } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { EmptyState, ErrorBox, PageHeader, Spinner } from '../../components/ui'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import type { Task } from '../../lib/types'
import { useApi } from '../../lib/useApi'
import TaskRow from './TaskRow'

const TABS = [
  { key: 'open', label: 'To do' },
  { key: 'completed', label: 'Completed' },
]

/** Field staff: only the tasks given to them, with the complaint's photo and directions to the spot. */
export default function MyTasks() {
  const { user } = useAuth()
  const [status, setStatus] = useState('open')
  const tasks = useApi(() => api.get<Task[]>('/api/tasks', { status, mine: true }), [status])
  const overdue = tasks.data?.filter((t) => t.is_overdue).length ?? 0
  const where = [user?.office?.name ?? user?.department?.name, user?.jurisdiction?.name].filter(Boolean).join(' · ')

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader title="My tasks" subtitle={where || undefined} />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="flex rounded-lg border border-slate-200 bg-white p-1">
          {TABS.map((t) => (
            <button key={t.key} onClick={() => setStatus(t.key)}
              className={`rounded-md px-4 py-1.5 text-sm ${status === t.key ? 'bg-blue-600 text-white' : 'text-slate-600 hover:bg-slate-100'}`}>{t.label}</button>
          ))}
        </div>
        {overdue > 0 && <span className="ml-auto text-sm font-medium text-red-600">{overdue} past due</span>}
      </div>
      {tasks.error && <ErrorBox message={tasks.error} onRetry={() => tasks.reload()} />}
      {tasks.loading ? <Spinner /> : !tasks.data?.length ? (
        <div className="card"><EmptyState title={status === 'open' ? 'Nothing to do right now' : 'No completed tasks yet'}
          hint={status === 'open' ? 'New tasks given to you appear here and under Notifications.' : undefined} /></div>
      ) : (
        <div className="space-y-4">
          {tasks.data.map((t) => <TaskCard key={t.id} task={t} onChanged={() => tasks.reload(true)} />)}
        </div>
      )}
    </div>
  )
}

function TaskCard({ task, onChanged }: { task: Task; onChanged: () => void }) {
  const c = task.complaint
  const hasSpot = c && c.latitude !== null && c.longitude !== null
  return (
    <div className="card overflow-hidden">
      {c && (
        <div className="flex gap-3 border-b border-slate-100 p-4">
          {c.thumbnail
            ? <img src={c.thumbnail} alt="" className="h-20 w-20 shrink-0 rounded-lg object-cover" />
            : <div className="flex h-20 w-20 shrink-0 items-center justify-center rounded-lg bg-slate-100"><MapPin className="h-6 w-6 text-slate-400" /></div>}
          <div className="min-w-0 flex-1">
            <Link to={`/app/complaints/${c.id}`} className="font-medium text-blue-700 hover:underline">{c.title}</Link>
            <div className="font-mono text-xs text-slate-500">{c.tracking_code}</div>
            {(c.address || c.landmark) && (
              <p className="mt-1 text-sm text-slate-600">{[c.address, c.landmark && `near ${c.landmark}`].filter(Boolean).join(', ')}</p>
            )}
            {hasSpot && (
              <a className="mt-1 inline-flex items-center gap-1 text-sm font-medium text-blue-700 hover:underline" target="_blank" rel="noreferrer"
                href={`https://www.google.com/maps/dir/?api=1&destination=${c.latitude},${c.longitude}`}>
                <Navigation className="h-3.5 w-3.5" /> Directions
              </a>
            )}
          </div>
        </div>
      )}
      <div className="p-3"><TaskRow task={task} onChanged={onChanged} /></div>
    </div>
  )
}
