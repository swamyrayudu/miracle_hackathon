import { Check, Crosshair, Pencil, PenLine, Trash2, Upload, UserPlus, X } from 'lucide-react'
import { useRef, useState } from 'react'
import { api, errorMessage } from '../../../lib/api'
import { CATEGORY_COLORS, ROLE_LABELS } from '../../../lib/format'
import { readBoundaryFile } from './geo'
import type { DraftOffice, Geometry, GeoDepartment, GeoOffice, Officer } from './types'

export function Notice({ tone, children }: { tone: 'ok' | 'error' | 'info' | 'warn'; children: React.ReactNode }) {
  const cls = { ok: 'border-emerald-200 bg-emerald-50 text-emerald-800', error: 'border-red-200 bg-red-50 text-red-700',
    info: 'border-blue-200 bg-blue-50 text-blue-800', warn: 'border-amber-200 bg-amber-50 text-amber-800' }[tone]
  return <div className={`rounded-lg border px-3 py-2 text-sm ${cls}`}>{children}</div>
}

/** Upload a GeoJSON/KML boundary; the server validates it on save. */
export function BoundaryFileButton({ onLoaded, onError }: { onLoaded: (g: Geometry) => void; onError: (m: string) => void }) {
  const ref = useRef<HTMLInputElement>(null)
  return (
    <>
      <button type="button" className="btn-secondary !px-2.5 !py-1.5 text-xs" onClick={() => ref.current?.click()}><Upload className="h-3.5 w-3.5" /> Upload file</button>
      <input ref={ref} type="file" accept=".geojson,.json,.kml" className="hidden" onChange={async (e) => {
        const f = e.target.files?.[0]
        if (!f) return
        try { onLoaded(await readBoundaryFile(f) as Geometry) } catch (err) { onError(errorMessage(err)) }
        e.target.value = ''
      }} />
    </>
  )
}

export function BoundaryControls({ geometry, drawing, label, onDraw, onEdit, onClear, onUpload, onError }: {
  geometry: Geometry | null; drawing: boolean; label: string
  onDraw: () => void; onEdit: (() => void) | null; onClear: () => void; onUpload: (g: Geometry) => void; onError: (m: string) => void
}) {
  return (
    <div>
      <div className="label">{label}</div>
      <div className="mb-2 text-xs text-slate-500">
        {geometry ? (geometry.type === 'MultiPolygon' ? `Set (${geometry.coordinates.length} parts)` : 'Set') : 'Not set yet'}
      </div>
      {!drawing && (
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-secondary !px-2.5 !py-1.5 text-xs" onClick={onDraw}><PenLine className="h-3.5 w-3.5" /> {geometry ? 'Redraw' : 'Draw on map'}</button>
          {geometry && onEdit && <button type="button" className="btn-secondary !px-2.5 !py-1.5 text-xs" onClick={onEdit}><Pencil className="h-3.5 w-3.5" /> Edit shape</button>}
          <BoundaryFileButton onLoaded={onUpload} onError={onError} />
          {geometry && <button type="button" className="btn-secondary !px-2.5 !py-1.5 text-xs text-red-600" onClick={onClear}><X className="h-3.5 w-3.5" /> Remove</button>}
        </div>
      )}
    </div>
  )
}

export default function OfficePanel(props: {
  draft: DraftOffice
  office: GeoOffice | null
  departments: GeoDepartment[]
  officers: Officer[]
  jurisdictionName: (id: number) => string
  drawing: boolean
  placing: boolean
  onChange: (patch: Partial<DraftOffice>) => void
  onStartDraw: (edit: boolean) => void
  onPlace: () => void
  onSaved: (id: number, message: string) => void
  onDeleted: (message: string) => void
  onClose: () => void
}) {
  const { draft, office, onChange } = props
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [staffOpen, setStaffOpen] = useState(false)
  const dept = props.departments.find((d) => d.id === draft.department_id)
  const color = CATEGORY_COLORS[dept?.category ?? ''] ?? '#475569'
  const missing = [
    draft.latitude === null && 'place the office on the map',
    !draft.location_verified && 'tick “Location verified”',
    !draft.service_area && 'draw or upload its service area',
  ].filter(Boolean) as string[]

  const save = async () => {
    if (!draft.name.trim() || !draft.department_id) { setError('Enter the office name and choose its department'); return }
    setBusy(true); setError(null)
    const body = {
      department_id: draft.department_id, name: draft.name.trim(), code: draft.code, address: draft.address, phone: draft.phone,
      email: draft.email, latitude: draft.latitude, longitude: draft.longitude, service_area: draft.service_area,
      location_verified: draft.location_verified, notes: draft.notes,
    }
    try {
      let id = draft.id
      if (id === null) id = (await api.post<{ id: number }>('/api/admin/geo/offices', body)).id
      else await api.patch(`/api/admin/geo/offices/${id}`, body)
      const wantRouting = draft.routing_enabled && missing.length === 0
      const r = await api.patch<{ routing_enabled: boolean }>(`/api/admin/geo/offices/${id}`, { routing_enabled: wantRouting })
      props.onSaved(id, r.routing_enabled ? `${draft.name} saved. Complaints inside its service area now go to this office.`
        : `${draft.name} saved. Automatic routing is off for this office.`)
    } catch (e) { setError(errorMessage(e)) } finally { setBusy(false) }
  }

  const remove = async () => {
    if (!office || !window.confirm(`Remove ${office.name} and its service area? Staff accounts stay, but are no longer linked to this office.`)) return
    setBusy(true); setError(null)
    try { await api.delete(`/api/admin/geo/offices/${office.id}`); props.onDeleted(`${office.name} removed.`) }
    catch (e) { setError(errorMessage(e)) } finally { setBusy(false) }
  }

  const byJur = new Map<number, GeoDepartment[]>()
  props.departments.forEach((d) => byJur.set(d.jurisdiction_id, [...(byJur.get(d.jurisdiction_id) ?? []), d]))

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="text-xs font-medium uppercase tracking-wide" style={{ color }}>{dept?.category_label ?? 'New office'}</div>
          <h3 className="text-lg font-semibold text-slate-900">{draft.id === null ? 'Add an office' : office?.name}</h3>
          {office?.source === 'excel' && <div className="text-xs text-slate-500">Imported from Excel</div>}
        </div>
        <button onClick={props.onClose} className="rounded-lg p-1 text-slate-400 hover:bg-slate-100" aria-label="Close"><X className="h-5 w-5" /></button>
      </div>

      {error && <Notice tone="error">{error}</Notice>}

      <div className="space-y-3">
        <div>
          <label className="label" htmlFor="o-name">Office name</label>
          <input id="o-name" className="input" value={draft.name} onChange={(e) => onChange({ name: e.target.value })} placeholder="e.g. AE Operation Section, Sarpavaram" />
        </div>
        <div>
          <label className="label" htmlFor="o-dept">Department</label>
          <select id="o-dept" className="input" value={draft.department_id} onChange={(e) => onChange({ department_id: e.target.value ? Number(e.target.value) : '' })}>
            <option value="">Choose…</option>
            {[...byJur.entries()].map(([jid, ds]) => (
              <optgroup key={jid} label={props.jurisdictionName(jid)}>
                {ds.map((d) => <option key={d.id} value={d.id}>{d.name} ({d.category_label})</option>)}
              </optgroup>
            ))}
          </select>
        </div>
        <div>
          <label className="label" htmlFor="o-addr">Address</label>
          <textarea id="o-addr" className="input" rows={2} value={draft.address} onChange={(e) => onChange({ address: e.target.value })} />
        </div>
        <div className="grid grid-cols-2 gap-2">
          <div><label className="label" htmlFor="o-phone">Phone</label><input id="o-phone" className="input" value={draft.phone} onChange={(e) => onChange({ phone: e.target.value })} /></div>
          <div><label className="label" htmlFor="o-code">Office code</label><input id="o-code" className="input" value={draft.code} onChange={(e) => onChange({ code: e.target.value })} /></div>
        </div>
        <div><label className="label" htmlFor="o-email">Email</label><input id="o-email" className="input" value={draft.email} onChange={(e) => onChange({ email: e.target.value })} /></div>
      </div>

      <div className="space-y-3 rounded-lg border border-slate-200 p-3">
        <div>
          <div className="label">Office location</div>
          <div className="text-xs text-slate-500">
            {draft.latitude !== null ? <>Pin at {draft.latitude.toFixed(5)}, {draft.longitude!.toFixed(5)} — drag the pin on the map to adjust.</> : 'Not on the map yet.'}
          </div>
          <button type="button" className={`mt-2 ${props.placing ? 'btn-primary' : 'btn-secondary'} !px-2.5 !py-1.5 text-xs`} onClick={props.onPlace}>
            <Crosshair className="h-3.5 w-3.5" /> {props.placing ? 'Click the exact spot on the map…' : draft.latitude !== null ? 'Move by clicking the map' : 'Place on the map'}
          </button>
        </div>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-0.5" checked={draft.location_verified} disabled={draft.latitude === null}
            onChange={(e) => onChange({ location_verified: e.target.checked })} />
          <span><b>Location verified</b><span className="block text-xs text-slate-500">I have checked the pin is at the real office.</span></span>
        </label>
        <BoundaryControls geometry={draft.service_area} drawing={props.drawing} label="Service area (official jurisdiction of this office)"
          onDraw={() => props.onStartDraw(false)} onEdit={() => props.onStartDraw(true)}
          onClear={() => onChange({ service_area: null, routing_enabled: false })} onUpload={(g) => onChange({ service_area: g })} onError={setError} />
        {office?.service_area_km2 != null && draft.service_area === office.service_area && <div className="text-xs text-slate-500">About {office.service_area_km2} km²</div>}
      </div>

      <div className="rounded-lg border border-slate-200 p-3">
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-0.5" checked={draft.routing_enabled && missing.length === 0} disabled={missing.length > 0}
            onChange={(e) => onChange({ routing_enabled: e.target.checked })} />
          <span><b>Automatic routing</b>
            <span className="block text-xs text-slate-500">Send complaints located inside the service area straight to this office.</span>
          </span>
        </label>
        {missing.length > 0 && <div className="mt-2 text-xs text-amber-700">To switch this on: {missing.join(', ')}.</div>}
      </div>

      <div>
        <label className="label" htmlFor="o-notes">Notes for administrators</label>
        <textarea id="o-notes" className="input" rows={2} value={draft.notes} onChange={(e) => onChange({ notes: e.target.value })} />
      </div>

      <div className="flex gap-2">
        <button className="btn-primary flex-1" disabled={busy || props.drawing} onClick={save}><Check className="h-4 w-4" /> {busy ? 'Saving…' : 'Save office'}</button>
        {office && <button className="btn-danger" disabled={busy} onClick={remove} aria-label="Remove office"><Trash2 className="h-4 w-4" /></button>}
      </div>

      {office && (
        <div className="border-t border-slate-100 pt-4">
          <div className="mb-2 flex items-center justify-between">
            <div className="text-sm font-semibold text-slate-800">Staff who handle this office's complaints</div>
            <button className="btn-secondary !px-2.5 !py-1.5 text-xs" onClick={() => setStaffOpen(!staffOpen)}><UserPlus className="h-3.5 w-3.5" /> Add</button>
          </div>
          {office.staff.length === 0 && <div className="text-xs text-slate-500">No one yet. Complaints still reach the department's officers who are not tied to an office.</div>}
          <ul className="space-y-1">
            {office.staff.map((u) => (
              <li key={u.id} className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-1.5 text-sm">
                <span><span className="font-medium">{u.full_name}</span> <span className="text-xs text-slate-500">{u.role ? `${ROLE_LABELS[u.role]} · ` : ''}{u.designation || u.email}</span></span>
                <button className="text-xs text-slate-500 hover:text-red-600" onClick={async () => {
                  try { await api.patch(`/api/admin/geo/staff/${u.id}`, { office_id: null }); props.onSaved(office.id, `${u.full_name} unlinked from ${office.name}.`) }
                  catch (e) { setError(errorMessage(e)) }
                }}>Unlink</button>
              </li>
            ))}
          </ul>
          {staffOpen && <StaffForm office={office} officers={props.officers} onDone={(m) => { setStaffOpen(false); props.onSaved(office.id, m) }} onError={setError} />}
        </div>
      )}
    </div>
  )
}

function StaffForm({ office, officers, onDone, onError }: { office: GeoOffice; officers: Officer[]; onDone: (m: string) => void; onError: (m: string) => void }) {
  const [mode, setMode] = useState<'link' | 'new'>('link')
  const [userId, setUserId] = useState('')
  const [f, setF] = useState({ full_name: '', email: '', password: '', designation: '', phone: '', role: 'department_officer' })
  const [busy, setBusy] = useState(false)
  const candidates = officers.filter((u) => u.office_id !== office.id && (u.department_id === office.department_id || u.department_id === null))

  const submit = async () => {
    setBusy(true)
    try {
      if (mode === 'link') {
        const u = officers.find((x) => x.id === Number(userId))
        if (!u) throw new Error('Choose an officer')
        await api.patch(`/api/admin/geo/staff/${u.id}`, { office_id: office.id })
        onDone(`${u.full_name} now handles ${office.name}.`)
      } else {
        await api.post(`/api/admin/geo/offices/${office.id}/staff`, f)
        onDone(`Account created for ${f.full_name}. Share the email and password with them privately.`)
      }
    } catch (e) { onError(errorMessage(e)) } finally { setBusy(false) }
  }

  return (
    <div className="mt-3 space-y-2 rounded-lg border border-slate-200 p-3">
      <div className="flex gap-1 text-xs">
        <button className={`rounded px-2 py-1 ${mode === 'link' ? 'bg-blue-600 text-white' : 'bg-slate-100'}`} onClick={() => setMode('link')}>Existing officer</button>
        <button className={`rounded px-2 py-1 ${mode === 'new' ? 'bg-blue-600 text-white' : 'bg-slate-100'}`} onClick={() => setMode('new')}>New account</button>
      </div>
      {mode === 'link' ? (
        <select className="input" value={userId} onChange={(e) => setUserId(e.target.value)}>
          <option value="">Choose an officer of this department…</option>
          {candidates.map((u) => <option key={u.id} value={u.id}>{u.full_name} — {u.email}</option>)}
        </select>
      ) : (
        <div className="grid gap-2">
          <input className="input" placeholder="Full name" value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} />
          <input className="input" placeholder="Official email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
          <select className="input" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })} aria-label="Role">
            {['department_officer', 'supervisor', 'field_staff'].map((r) => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}
          </select>
          <input className="input" placeholder="Designation (e.g. Assistant Engineer)" value={f.designation} onChange={(e) => setF({ ...f, designation: e.target.value })} />
          <input className="input" type="password" placeholder="Temporary password (8+ characters)" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} autoComplete="new-password" />
        </div>
      )}
      <button className="btn-primary w-full" disabled={busy} onClick={submit}>{busy ? 'Saving…' : mode === 'link' ? 'Link to office' : 'Create account'}</button>
    </div>
  )
}
