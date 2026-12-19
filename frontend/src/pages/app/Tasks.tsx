import { useState } from 'react'
import { EmptyState, ErrorBox, PageHeader, Spinner } from '../../components/ui'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import type { Department, Task } from '../../lib/types'
import { useApi } from '../../lib/useApi'
import TaskRow from './TaskRow'

const TABS = [
  { key: 'open', label: 'Open' },
  { key: 'in_progress', label: 'In progress' },
  { key: 'blocked', label: 'Blocked' },
  { key: 'completed', label: 'Completed' },
  { key: '', label: 'All' },
]

export default function Tasks() {
  const { user } = useAuth()
  const [status, setStatus] = useState('open')
  const [department, setDepartment] = useState('')
  const [mine, setMine] = useState(false)
  const tasks = useApi(() => api.get<Task[]>('/api/tasks', { status, department_id: department, mine }), [status, department, mine])
  const depts = useApi(() => user?.role === 'department_officer' ? Promise.resolve([]) : api.get<Department[]>('/api/departments'), [])
  const overdue = tasks.data?.filter((t) => t.is_overdue).length ?? 0

  return (
    <div>
      <PageHeader title="Department tasks"
        subtitle={user?.department ? `${user.department.name} (${user.department.code})` : 'Track work across departments'} />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="flex rounded-lg border border-slate-200 bg-white p-1">
          {TABS.map((t) => (
            <button key={t.key} onClick={() => setStatus(t.key)}
              className={`rounded-md px-3 py-1.5 text-sm ${status === t.key ? 'bg-blue-600 text-white' : 'text-slate-600 hover:bg-slate-100'}`}>{t.label}</button>
          ))}
        </div>
        {depts.data && depts.data.length > 0 && (
          <select className="input w-auto" value={department} onChange={(e) => setDepartment(e.target.value)}>
            <option value="">All departments</option>
            {depts.data.map((d) => <option key={d.id} value={d.id}>{d.code} · {d.name}</option>)}
          </select>
        )}
        <label className="flex items-center gap-2 text-sm text-slate-600"><input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} /> Assigned to me</label>
        {overdue > 0 && <span className="ml-auto text-sm font-medium text-red-600">{overdue} overdue</span>}
      </div>
      {tasks.error && <ErrorBox message={tasks.error} onRetry={() => tasks.reload()} />}
      {tasks.loading ? <Spinner /> : !tasks.data?.length ? <div className="card"><EmptyState title="No tasks here" /></div> : (
        <div className="space-y-3">
          {tasks.data.map((t) => <TaskRow key={t.id} task={t} allTasks={tasks.data ?? []} showComplaint onChanged={() => tasks.reload(true)} />)}
        </div>
      )}
    </div>
  )
}
