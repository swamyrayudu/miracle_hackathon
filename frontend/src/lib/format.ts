export const CATEGORY_LABELS: Record<string, string> = {
  roads: 'Roads',
  water: 'Water Supply',
  electricity: 'Electricity',
  sanitation: 'Sanitation',
  drainage: 'Drainage',
  construction: 'Construction & Town Planning',
  public_services: 'Other / Public Services',
  unclassified: 'Unclassified',
}

export const STATUS_LABELS: Record<string, string> = {
  submitted: 'Submitted',
  analyzing: 'AI analysing',
  under_review: 'Under review',
  assigned: 'Assigned',
  in_progress: 'In progress',
  pending_closure: 'Awaiting closure',
  closed: 'Closed',
  rejected: 'Rejected',
  duplicate: 'Duplicate',
  pending: 'Pending',
  blocked: 'Blocked',
  completed: 'Completed',
  cancelled: 'Cancelled',
  on_track: 'On track',
  at_risk: 'At risk',
  breached: 'Overdue',
  met: 'Met',
  missed: 'Missed',
}

export const STATUS_STYLES: Record<string, string> = {
  submitted: 'bg-slate-100 text-slate-700 ring-slate-200',
  analyzing: 'bg-violet-50 text-violet-700 ring-violet-200',
  under_review: 'bg-amber-50 text-amber-700 ring-amber-200',
  assigned: 'bg-blue-50 text-blue-700 ring-blue-200',
  in_progress: 'bg-sky-50 text-sky-700 ring-sky-200',
  pending_closure: 'bg-indigo-50 text-indigo-700 ring-indigo-200',
  closed: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  rejected: 'bg-red-50 text-red-700 ring-red-200',
  duplicate: 'bg-slate-100 text-slate-500 ring-slate-200',
  pending: 'bg-slate-100 text-slate-700 ring-slate-200',
  blocked: 'bg-orange-50 text-orange-700 ring-orange-200',
  completed: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  cancelled: 'bg-slate-100 text-slate-500 ring-slate-200',
  on_track: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  at_risk: 'bg-amber-50 text-amber-700 ring-amber-200',
  breached: 'bg-red-50 text-red-700 ring-red-200',
  met: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  missed: 'bg-orange-50 text-orange-700 ring-orange-200',
}

export const PRIORITY_STYLES: Record<string, string> = {
  critical: 'bg-red-600 text-white ring-red-600',
  high: 'bg-orange-100 text-orange-800 ring-orange-200',
  medium: 'bg-yellow-50 text-yellow-800 ring-yellow-200',
  low: 'bg-slate-100 text-slate-600 ring-slate-200',
}

export const PRIORITY_COLORS: Record<string, string> = {
  critical: '#dc2626',
  high: '#ea580c',
  medium: '#ca8a04',
  low: '#64748b',
}

/** One colour per department type: map pins, service areas and legends. */
export const CATEGORY_COLORS: Record<string, string> = {
  electricity: '#d97706',
  water: '#0284c7',
  sanitation: '#16a34a',
  drainage: '#0d9488',
  roads: '#7c3aed',
  construction: '#db2777',
  public_services: '#475569',
}

export const ROUTING_LABELS: Record<string, string> = {
  office: 'Sent to office',
  department: 'Sent to department',
  manual_review: 'Needs manual routing',
  admin: 'Routed by administrator',
}

export const CHART_COLORS = ['#2563eb', '#0891b2', '#7c3aed', '#16a34a', '#ea580c', '#db2777', '#64748b']

export const ROLE_LABELS: Record<string, string> = {
  super_admin: 'State Administrator',
  jurisdiction_lead: 'Jurisdiction Lead',
  department_officer: 'Department Officer',
  supervisor: 'Supervisor',
  field_staff: 'Field Staff',
}

export const ROLE_HELP: Record<string, string> = {
  super_admin: 'Everything, in every district. Manages locations, offices and user accounts.',
  jurisdiction_lead: 'All complaints of their district or local body. Assigns work to departments and approves closure.',
  department_officer: 'Complaints of their department (or office). Creates tasks and gives them to field staff.',
  supervisor: 'Watches their department\'s (or office\'s) complaints, tasks and staff. Cannot change them.',
  field_staff: 'Only the tasks given to them. Starts and completes them and uploads photos of the work.',
}

/** Where each role lands after signing in. */
export function homePath(role: string | undefined) {
  if (role === 'field_staff') return '/app/my-tasks'
  if (role === 'department_officer' || role === 'supervisor') return '/app/department'
  return '/app'
}

export function fmtDate(iso: string | null | undefined, withTime = true) {
  if (!iso) return '—'
  const d = new Date(iso)
  return d.toLocaleString('en-IN', withTime
    ? { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }
    : { day: '2-digit', month: 'short', year: 'numeric' })
}

export function timeAgo(iso: string | null | undefined) {
  if (!iso) return '—'
  const diff = (Date.now() - new Date(iso).getTime()) / 1000
  const abs = Math.abs(diff)
  const units: [number, string][] = [[86400, 'day'], [3600, 'hour'], [60, 'minute']]
  for (const [s, name] of units) {
    if (abs >= s) {
      const n = Math.floor(abs / s)
      return diff >= 0 ? `${n} ${name}${n > 1 ? 's' : ''} ago` : `in ${n} ${name}${n > 1 ? 's' : ''}`
    }
  }
  return 'just now'
}

export function dueLabel(iso: string | null | undefined, done = false) {
  if (!iso) return { text: 'No deadline', overdue: false }
  const ms = new Date(iso).getTime() - Date.now()
  if (done) return { text: fmtDate(iso, false), overdue: false }
  const hours = Math.round(Math.abs(ms) / 3600000)
  const text = hours >= 48 ? `${Math.round(hours / 24)} days` : `${hours} h`
  return ms < 0 ? { text: `Overdue by ${text}`, overdue: true } : { text: `Due in ${text}`, overdue: false }
}

export function humanize(key: string) {
  return key.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}

export function inr(n: number | null | undefined) {
  if (n === null || n === undefined) return '—'
  return '₹' + n.toLocaleString('en-IN')
}
