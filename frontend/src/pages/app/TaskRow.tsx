import { Camera, CheckCircle2, Link2, Loader2, Pause, Play, Sparkles } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ErrorBox, Modal, PriorityBadge, StatusBadge } from '../../components/ui'
import { api, errorMessage } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { dueLabel, fmtDate } from '../../lib/format'
import type { Task } from '../../lib/types'

export default function TaskRow({ task, allTasks, onChanged, showComplaint = false }: {
  task: Task; allTasks?: Task[]; onChanged: () => void; showComplaint?: boolean
}) {
  const { user } = useAuth()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [completing, setCompleting] = useState(false)
  const canEdit = user?.role === 'super_admin' || user?.role === 'jurisdiction_lead' || user?.department_id === task.department.id
  const done = ['completed', 'cancelled'].includes(task.status)
  const due = dueLabel(task.due_at, done)
  const deps = (allTasks ?? []).filter((t) => task.depends_on.includes(t.id))
  const waiting = deps.filter((d) => !['completed', 'cancelled'].includes(d.status))

  const setStatus = async (status: string, completion_notes?: string) => {
    setBusy(true); setError(null)
    try {
      await api.patch(`/api/tasks/${task.id}`, { status, ...(completion_notes !== undefined ? { completion_notes } : {}) })
      onChanged()
      return true
    } catch (e) {
      setError(errorMessage(e))
      return false
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className={`rounded-lg border p-3 ${due.overdue ? 'border-red-200 bg-red-50/40' : 'border-slate-200'}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium text-slate-800">{task.title}</span>
            {task.ai_generated && <span title="From the AI plan"><Sparkles className="h-3.5 w-3.5 text-violet-500" /></span>}
          </div>
          <div className="mt-0.5 text-xs text-slate-500">
            {task.department.name} <span className="font-mono">({task.department.code})</span>
            {task.assigned_to && ` · ${task.assigned_to.full_name}`}
            {' · '}<span className={due.overdue ? 'font-medium text-red-600' : ''}>{done ? `Completed ${fmtDate(task.completed_at)}` : due.text}</span>
          </div>
          {showComplaint && task.complaint && (
            <Link to={`/app/complaints/${task.complaint_id}`} className="mt-1 inline-block text-xs text-blue-700 hover:underline">
              {task.complaint.tracking_code} · {task.complaint.title}
            </Link>
          )}
          {deps.length > 0 && (
            <div className="mt-1 flex items-center gap-1 text-xs text-slate-500">
              <Link2 className="h-3 w-3" /> After: {deps.map((d) => `${d.title} (${d.department.code})`).join(', ')}
              {waiting.length > 0 && !done && <span className="ml-1 rounded bg-orange-100 px-1 text-orange-700">waiting</span>}
            </div>
          )}
          {task.completion_notes && <p className="mt-1 text-xs text-slate-600">Notes: {task.completion_notes}</p>}
        </div>
        <div className="flex items-center gap-2"><PriorityBadge priority={task.priority} /><StatusBadge status={task.status} /></div>
      </div>
      {canEdit && !done && (
        <div className="mt-3 flex flex-wrap gap-2">
          {task.status !== 'in_progress' && <button className="btn-secondary py-1 text-xs" disabled={busy || waiting.length > 0} onClick={() => setStatus('in_progress')}><Play className="h-3.5 w-3.5" /> Start</button>}
          {task.status === 'in_progress' && <button className="btn-secondary py-1 text-xs" disabled={busy} onClick={() => setStatus('blocked')}><Pause className="h-3.5 w-3.5" /> Blocked</button>}
          <button className="btn-success py-1 text-xs" disabled={busy || waiting.length > 0} onClick={() => setCompleting(true)}><CheckCircle2 className="h-3.5 w-3.5" /> Complete</button>
          {busy && <Loader2 className="h-4 w-4 animate-spin text-slate-400" />}
        </div>
      )}
      {error && <div className="mt-2"><ErrorBox message={error} /></div>}
      {completing && <CompleteModal task={task} onClose={() => setCompleting(false)} onDone={async (notes) => { if (await setStatus('completed', notes)) setCompleting(false) }} busy={busy} error={error} />}
    </div>
  )
}

function CompleteModal({ task, onClose, onDone, busy, error }: { task: Task; onClose: () => void; onDone: (notes: string) => void; busy: boolean; error: string | null }) {
  const [notes, setNotes] = useState(task.completion_notes ?? '')
  const [photo, setPhoto] = useState<File | null>(null)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [uploading, setUploading] = useState(false)
  const submit = async () => {
    if (photo) {
      setUploading(true); setUploadError(null)
      try {
        const f = new FormData(); f.append('photo', photo)
        await api.upload(`/api/tasks/${task.id}/evidence`, f)
      } catch (e) {
        setUploadError(errorMessage(e)); setUploading(false); return
      }
      setUploading(false)
    }
    onDone(notes.trim())
  }
  return (
    <Modal title={`Complete: ${task.title}`} onClose={onClose}>
      <label className="label">Work done *</label>
      <textarea className="input min-h-24" value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Describe what was done, materials used, etc." />
      <label className="label mt-3 flex items-center gap-2"><Camera className="h-4 w-4" /> Completion photo (recommended)</label>
      <input type="file" accept="image/jpeg,image/png,image/webp" onChange={(e) => setPhoto(e.target.files?.[0] ?? null)} className="text-sm" />
      {(uploadError || error) && <div className="mt-3"><ErrorBox message={uploadError ?? error ?? ''} /></div>}
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn-secondary" onClick={onClose}>Cancel</button>
        <button className="btn-success" disabled={busy || uploading || notes.trim().length < 3} onClick={submit}>{(busy || uploading) && <Loader2 className="h-4 w-4 animate-spin" />}Mark completed</button>
      </div>
    </Modal>
  )
}
