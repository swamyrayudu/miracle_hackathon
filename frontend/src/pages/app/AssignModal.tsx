import { Loader2, Plus, Sparkles, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { ErrorBox, Modal } from '../../components/ui'
import { api, errorMessage } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import type { ComplaintDetail, Department, Priority, User } from '../../lib/types'
import { ROLE_LABELS } from '../../lib/format'
import { useApi } from '../../lib/useApi'

interface Row {
  include: boolean
  department_id: number
  title: string
  description: string
  priority: Priority
  due_in_hours: number
  assigned_to_id: number | null
  depends_on: number[]
  ai_generated: boolean
}

/** Officials turn the AI plan into real department tasks: they can edit, drop or add tasks before assigning. */
export default function AssignModal({ complaint, onClose, onSaved }: { complaint: ComplaintDetail; onClose: () => void; onSaved: (d: ComplaintDetail) => void }) {
  const depts = useApi(() => api.get<(Department & { officers: User[] })[]>('/api/departments', { jurisdiction_id: complaint.jurisdiction?.id ?? undefined }), [])
  const { user } = useAuth()
  // a department officer plans work only for their own department; other departments' AI suggestions start unticked
  const ownOnly = user?.role === 'department_officer'
  const fallbackDept = ownOnly ? user?.department_id ?? 0 : complaint.department?.id ?? 0
  const fromAi = complaint.tasks.length === 0 ? (complaint.case?.recommended_tasks ?? []) : []
  const [rows, setRows] = useState<Row[]>(fromAi.length ? fromAi.map((t) => ({
    include: !ownOnly || (t.department_id ?? fallbackDept) === user?.department_id, department_id: t.department_id ?? fallbackDept, title: t.title, description: t.description ?? '',
    priority: complaint.priority, due_in_hours: t.estimated_hours, assigned_to_id: null, depends_on: t.depends_on, ai_generated: true,
  })) : [{ include: true, department_id: fallbackDept, title: '', description: '', priority: complaint.priority, due_in_hours: 72, assigned_to_id: null, depends_on: [], ai_generated: false }])
  const [notes, setNotes] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const update = (i: number, patch: Partial<Row>) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch, ai_generated: r.ai_generated && !('title' in patch || 'department_id' in patch) } : r)))

  const submit = async () => {
    const included = rows.map((r, i) => ({ r, i })).filter(({ r }) => r.include)
    if (!included.length) return setError('Select at least one task')
    if (included.some(({ r }) => !r.department_id || r.title.trim().length < 3)) return setError('Every task needs a department and a title (3+ characters)')
    const newIndex = new Map(included.map(({ i }, k) => [i, k]))
    const tasks = included.map(({ r }) => ({
      department_id: r.department_id, title: r.title.trim(), description: r.description, priority: r.priority,
      due_in_hours: r.due_in_hours, assigned_to_id: r.assigned_to_id || null, ai_generated: r.ai_generated,
      depends_on: r.depends_on.filter((d) => newIndex.has(d)).map((d) => newIndex.get(d)!),
    }))
    setBusy(true); setError(null)
    try {
      onSaved(await api.post<ComplaintDetail>(`/api/complaints/${complaint.id}/assign`, { tasks, notes }))
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal title="Assign tasks to departments" onClose={onClose} wide>
      {fromAi.length > 0 && (
        <div className="mb-4 flex gap-2 rounded-lg bg-violet-50 p-3 text-sm text-violet-800">
          <Sparkles className="h-4 w-4 shrink-0" /> Pre-filled from the Resolution Planning Agent. Review, edit or remove tasks: nothing is assigned until you confirm.
        </div>
      )}
      <div className="space-y-3">
        {rows.map((r, i) => {
          const dept = depts.data?.find((d) => d.id === r.department_id)
          return (
            <div key={i} className={`rounded-lg border p-3 ${r.include ? 'border-slate-200' : 'border-dashed border-slate-200 opacity-50'}`}>
              <div className="flex items-start gap-2">
                <input type="checkbox" className="mt-2.5" checked={r.include} onChange={(e) => update(i, { include: e.target.checked })} />
                <span className="mt-2 w-5 text-sm font-semibold text-slate-400">{i + 1}.</span>
                <div className="grid flex-1 gap-2 sm:grid-cols-6">
                  <input className="input sm:col-span-4" placeholder="Task title" value={r.title} onChange={(e) => update(i, { title: e.target.value })} />
                  <select className="input sm:col-span-2" value={r.department_id} onChange={(e) => update(i, { department_id: Number(e.target.value), assigned_to_id: null })}>
                    <option value={0}>Department…</option>
                    {depts.data?.map((d) => <option key={d.id} value={d.id}>{d.code} · {d.category_label}</option>)}
                  </select>
                  <select className="input sm:col-span-2" value={r.priority} onChange={(e) => update(i, { priority: e.target.value as Priority })}>
                    {['critical', 'high', 'medium', 'low'].map((p) => <option key={p} value={p}>{p} priority</option>)}
                  </select>
                  <label className="flex items-center gap-2 text-sm sm:col-span-2">
                    <span className="whitespace-nowrap text-slate-500">Due in</span>
                    <input type="number" min={1} max={2160} className="input" value={r.due_in_hours} onChange={(e) => update(i, { due_in_hours: Math.max(1, Number(e.target.value)) })} />
                    <span className="text-slate-500">h</span>
                  </label>
                  <select className="input sm:col-span-2" value={r.assigned_to_id ?? 0} onChange={(e) => update(i, { assigned_to_id: Number(e.target.value) || null })}>
                    <option value={0}>Not given to anyone yet</option>
                    {dept?.officers.filter((o) => o.role === 'field_staff' || o.role === 'department_officer').map((o) => (
                      <option key={o.id} value={o.id}>{o.full_name} · {ROLE_LABELS[o.role]}{o.office ? ` · ${o.office.name}` : ''}</option>
                    ))}
                  </select>
                  {depts.data && r.department_id > 0 && !dept && (
                    <p className="text-xs text-amber-700 sm:col-span-6">Suggested for another department. Only the lead can give work to other departments; leave it unticked or pick your department.</p>
                  )}
                  {i > 0 && (
                    <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600 sm:col-span-6">
                      <span>Starts after:</span>
                      {rows.slice(0, i).map((_, d) => (
                        <label key={d} className="flex items-center gap-1">
                          <input type="checkbox" checked={r.depends_on.includes(d)}
                            onChange={(e) => update(i, { depends_on: e.target.checked ? [...r.depends_on, d] : r.depends_on.filter((x) => x !== d) })} /> task {d + 1}
                        </label>
                      ))}
                    </div>
                  )}
                </div>
                <button className="mt-2 text-slate-400 hover:text-red-600" onClick={() => setRows((rs) => rs.filter((_, j) => j !== i).map((x) => ({
                  ...x, depends_on: x.depends_on.filter((d) => d !== i).map((d) => (d > i ? d - 1 : d)),
                })))} aria-label="Remove"><Trash2 className="h-4 w-4" /></button>
              </div>
            </div>
          )
        })}
      </div>
      <button className="btn-secondary mt-3" onClick={() => setRows((rs) => [...rs, { include: true, department_id: fallbackDept, title: '', description: '', priority: complaint.priority, due_in_hours: 72, assigned_to_id: null, depends_on: [], ai_generated: false }])}>
        <Plus className="h-4 w-4" /> Add task
      </button>
      <label className="label mt-4">Review notes (optional)</label>
      <input className="input" value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="e.g. Accepted AI plan; added road restoration" />
      {error && <div className="mt-3"><ErrorBox message={error} /></div>}
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn-secondary" onClick={onClose}>Cancel</button>
        <button className="btn-primary" disabled={busy} onClick={submit}>{busy && <Loader2 className="h-4 w-4 animate-spin" />}Assign {rows.filter((r) => r.include).length} task(s)</button>
      </div>
    </Modal>
  )
}
