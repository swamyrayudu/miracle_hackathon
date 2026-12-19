import { Map as MapIcon, Pencil, Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { api, errorMessage } from '../../../lib/api'
import { CATEGORY_COLORS, CATEGORY_LABELS } from '../../../lib/format'
import { Notice } from './OfficePanel'
import type { GeoDepartment, Overview } from './types'

const BODY_TYPES = ['District', 'Municipal Corporation', 'Municipality', 'Nagar Panchayat', 'Mandal']
const emptyDept = { id: 0, jurisdiction_id: '' as number | '', name: '', category: 'electricity', code: '', head_name: '', contact_phone: '', contact_email: '' }

export default function PlacesPanel({ data, onChanged, onBoundary }: {
  data: Overview
  onChanged: () => void
  onBoundary: (kind: 'jurisdiction' | 'area', id: number) => void
}) {
  const [msg, setMsg] = useState<{ tone: 'ok' | 'error'; text: string } | null>(null)
  const [dept, setDept] = useState<typeof emptyDept | null>(null)
  const [place, setPlace] = useState<{ name: string; body_type: string; parent_id: number | '' } | null>(null)
  const [area, setArea] = useState<{ name: string; kind: 'ward' | 'village'; jurisdiction_id: number | '' } | null>(null)
  const [catFilter, setCatFilter] = useState('')
  const jurName = (id: number | null) => data.jurisdictions.find((j) => j.id === id)?.name ?? '—'

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setMsg(null)
    try { await fn(); setMsg({ tone: 'ok', text: ok }); onChanged(); return true }
    catch (e) { setMsg({ tone: 'error', text: errorMessage(e) }); return false }
  }

  const saveDept = async () => {
    if (!dept) return
    if (!dept.name.trim() || !dept.jurisdiction_id) { setMsg({ tone: 'error', text: 'Enter the department name and choose its district or municipality' }); return }
    const body = { jurisdiction_id: dept.jurisdiction_id, name: dept.name.trim(), category: dept.category, head_name: dept.head_name,
      contact_phone: dept.contact_phone, contact_email: dept.contact_email }
    const ok = dept.id
      ? await run(() => api.patch(`/api/admin/geo/departments/${dept.id}`, body), `${dept.name} updated.`)
      : await run(() => api.post('/api/admin/geo/departments', { ...body, code: dept.code || null }), `${dept.name} added.`)
    if (ok) setDept(null)
  }

  const editDept = (d: GeoDepartment) => setDept({ id: d.id, jurisdiction_id: d.jurisdiction_id, name: d.name, category: d.category, code: d.code,
    head_name: d.head_name, contact_phone: d.contact_phone, contact_email: d.contact_email })

  const departments = data.departments.filter((d) => !catFilter || d.category === catFilter)
  const childrenOf = (id: number | null) => data.jurisdictions.filter((j) => j.parent_id === id)
  const ordered: { j: Overview['jurisdictions'][number]; depth: number }[] = []
  const walk = (id: number | null, depth: number) => childrenOf(id).forEach((j) => { ordered.push({ j, depth }); walk(j.id, depth + 1) })
  walk(null, 0)
  const seen = new Set(ordered.map((o) => o.j.id))
  data.jurisdictions.filter((j) => !seen.has(j.id)).forEach((j) => ordered.push({ j, depth: 0 })) // parent missing

  return (
    <div className="space-y-6">
      {msg && <Notice tone={msg.tone}>{msg.text}</Notice>}

      <div className="card overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-4 py-3">
          <div>
            <div className="font-semibold text-slate-900">Departments</div>
            <div className="text-xs text-slate-500">Each department can have many offices. Complaints are matched to a department by type.</div>
          </div>
          <div className="flex gap-2">
            <select className="input !w-auto" value={catFilter} onChange={(e) => setCatFilter(e.target.value)} aria-label="Filter by type">
              <option value="">All types</option>
              {data.categories.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
            </select>
            <button className="btn-primary" onClick={() => setDept({ ...emptyDept })}><Plus className="h-4 w-4" /> Add department</button>
          </div>
        </div>
        {dept && (
          <div className="grid gap-3 border-b border-slate-100 bg-slate-50 p-4 md:grid-cols-3">
            <div><label className="label">District / municipality</label>
              <select className="input" value={dept.jurisdiction_id} onChange={(e) => setDept({ ...dept, jurisdiction_id: e.target.value ? Number(e.target.value) : '' })}>
                <option value="">Choose…</option>
                {ordered.map(({ j, depth }) => <option key={j.id} value={j.id}>{'  '.repeat(depth)}{j.name} ({j.body_type})</option>)}
              </select></div>
            <div><label className="label">Department name</label><input className="input" value={dept.name} onChange={(e) => setDept({ ...dept, name: e.target.value })} placeholder="e.g. APEPDCL Kakinada Town" /></div>
            <div><label className="label">Type of complaints it handles</label>
              <select className="input" value={dept.category} onChange={(e) => setDept({ ...dept, category: e.target.value })}>
                {data.categories.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
              </select></div>
            {!dept.id && <div><label className="label">Department code (optional)</label><input className="input" value={dept.code} onChange={(e) => setDept({ ...dept, code: e.target.value })} placeholder="Created automatically" /></div>}
            <div><label className="label">Head of department</label><input className="input" value={dept.head_name} onChange={(e) => setDept({ ...dept, head_name: e.target.value })} /></div>
            <div><label className="label">Phone</label><input className="input" value={dept.contact_phone} onChange={(e) => setDept({ ...dept, contact_phone: e.target.value })} /></div>
            <div><label className="label">Email</label><input className="input" value={dept.contact_email} onChange={(e) => setDept({ ...dept, contact_email: e.target.value })} /></div>
            <div className="flex items-end gap-2 md:col-span-3">
              <button className="btn-primary" onClick={saveDept}>{dept.id ? 'Save changes' : 'Add department'}</button>
              <button className="btn-secondary" onClick={() => setDept(null)}>Cancel</button>
            </div>
          </div>
        )}
        <div className="overflow-x-auto">
          <table className="min-w-full text-sm">
            <thead className="table-head"><tr>
              <th className="px-4 py-2 text-left">Department</th><th className="px-4 py-2 text-left">Type</th><th className="px-4 py-2 text-left">Belongs to</th>
              <th className="px-4 py-2 text-right">Offices</th><th className="px-4 py-2 text-right">Officers</th><th className="px-4 py-2" />
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {departments.map((d) => (
                <tr key={d.id} className="hover:bg-slate-50">
                  <td className="px-4 py-2"><div className="font-medium text-slate-800">{d.name}</div><div className="font-mono text-xs text-slate-500">{d.code}</div></td>
                  <td className="px-4 py-2"><span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full" style={{ background: CATEGORY_COLORS[d.category] }} />{CATEGORY_LABELS[d.category] ?? d.category}</span></td>
                  <td className="px-4 py-2 text-slate-600">{d.jurisdiction_name} <span className="text-xs text-slate-400">{data.jurisdictions.find((j) => j.id === d.jurisdiction_id)?.body_type}</span></td>
                  <td className="px-4 py-2 text-right">{d.office_count}</td>
                  <td className="px-4 py-2 text-right">{d.officer_count}</td>
                  <td className="whitespace-nowrap px-4 py-2 text-right">
                    <button className="rounded p-1 text-slate-500 hover:bg-slate-100" onClick={() => editDept(d)} aria-label={`Edit ${d.name}`}><Pencil className="h-4 w-4" /></button>
                    <button className="rounded p-1 text-slate-500 hover:bg-red-50 hover:text-red-600" aria-label={`Delete ${d.name}`}
                      onClick={() => window.confirm(`Delete ${d.name} and its offices?`) && run(() => api.delete(`/api/admin/geo/departments/${d.id}`), `${d.name} deleted.`)}>
                      <Trash2 className="h-4 w-4" /></button>
                  </td>
                </tr>
              ))}
              {departments.length === 0 && <tr><td colSpan={6} className="px-4 py-8 text-center text-slate-500">No departments of this type yet.</td></tr>}
            </tbody>
          </table>
        </div>
      </div>

      <div className="grid gap-6 xl:grid-cols-2">
        <div className="card overflow-hidden">
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
            <div><div className="font-semibold text-slate-900">Districts, municipalities and mandals</div>
              <div className="text-xs text-slate-500">Boundaries tell the system which local body a complaint falls in.</div></div>
            <button className="btn-secondary" onClick={() => setPlace({ name: '', body_type: 'Municipality', parent_id: '' })}><Plus className="h-4 w-4" /> Add</button>
          </div>
          {place && (
            <div className="grid gap-2 border-b border-slate-100 bg-slate-50 p-4 sm:grid-cols-3">
              <input className="input" placeholder="Name" value={place.name} onChange={(e) => setPlace({ ...place, name: e.target.value })} />
              <select className="input" value={place.body_type} onChange={(e) => setPlace({ ...place, body_type: e.target.value })}>{BODY_TYPES.map((t) => <option key={t}>{t}</option>)}</select>
              <select className="input" value={place.parent_id} onChange={(e) => setPlace({ ...place, parent_id: e.target.value ? Number(e.target.value) : '' })}>
                <option value="">Part of… (optional)</option>
                {data.jurisdictions.map((j) => <option key={j.id} value={j.id}>{j.name} ({j.body_type})</option>)}
              </select>
              <div className="flex gap-2 sm:col-span-3">
                <button className="btn-primary" onClick={async () => {
                  if (await run(() => api.post('/api/admin/geo/jurisdictions', { name: place.name, body_type: place.body_type, parent_id: place.parent_id || null }), `${place.name} added. Draw its boundary on the map next.`)) setPlace(null)
                }}>Add</button>
                <button className="btn-secondary" onClick={() => setPlace(null)}>Cancel</button>
              </div>
            </div>
          )}
          <ul className="max-h-[420px] divide-y divide-slate-100 overflow-auto text-sm">
            {ordered.map(({ j, depth }) => (
              <li key={j.id} className="flex items-center justify-between gap-2 px-4 py-2" style={{ paddingLeft: 16 + depth * 18 }}>
                <div className="min-w-0">
                  <div className="truncate font-medium text-slate-800">{j.name} <span className="text-xs font-normal text-slate-500">{j.body_type}</span></div>
                  <div className={`text-xs ${j.boundary ? 'text-emerald-700' : 'text-amber-700'}`}>{j.boundary ? 'Boundary set' : j.center_lat !== null ? `No boundary — using a ${j.radius_km} km circle around the centre` : 'No boundary'}</div>
                </div>
                <div className="flex shrink-0 gap-1">
                  <button className="btn-secondary !px-2 !py-1 text-xs" onClick={() => onBoundary('jurisdiction', j.id)}><MapIcon className="h-3.5 w-3.5" /> Boundary</button>
                  <button className="rounded p-1 text-slate-400 hover:bg-red-50 hover:text-red-600" aria-label={`Delete ${j.name}`}
                    onClick={() => window.confirm(`Delete ${j.name}?`) && run(() => api.delete(`/api/admin/geo/jurisdictions/${j.id}`), `${j.name} deleted.`)}><Trash2 className="h-4 w-4" /></button>
                </div>
              </li>
            ))}
          </ul>
        </div>

        <div className="card overflow-hidden">
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
            <div><div className="font-semibold text-slate-900">Wards and villages</div>
              <div className="text-xs text-slate-500">Optional. Used to show the ward on complaints.</div></div>
            <button className="btn-secondary" onClick={() => setArea({ name: '', kind: 'ward', jurisdiction_id: '' })}><Plus className="h-4 w-4" /> Add</button>
          </div>
          {area && (
            <div className="grid gap-2 border-b border-slate-100 bg-slate-50 p-4 sm:grid-cols-3">
              <input className="input" placeholder="Name or number" value={area.name} onChange={(e) => setArea({ ...area, name: e.target.value })} />
              <select className="input" value={area.kind} onChange={(e) => setArea({ ...area, kind: e.target.value as 'ward' | 'village' })}><option value="ward">Ward</option><option value="village">Village</option></select>
              <select className="input" value={area.jurisdiction_id} onChange={(e) => setArea({ ...area, jurisdiction_id: e.target.value ? Number(e.target.value) : '' })}>
                <option value="">In…</option>
                {data.jurisdictions.map((j) => <option key={j.id} value={j.id}>{j.name} ({j.body_type})</option>)}
              </select>
              <div className="flex gap-2 sm:col-span-3">
                <button className="btn-primary" onClick={async () => {
                  if (await run(() => api.post('/api/admin/geo/areas', { name: area.name, kind: area.kind, jurisdiction_id: area.jurisdiction_id || null }), `${area.name} added.`)) setArea(null)
                }}>Add</button>
                <button className="btn-secondary" onClick={() => setArea(null)}>Cancel</button>
              </div>
            </div>
          )}
          <ul className="max-h-[420px] divide-y divide-slate-100 overflow-auto text-sm">
            {data.areas.map((a) => (
              <li key={a.id} className="flex items-center justify-between gap-2 px-4 py-2">
                <div className="min-w-0">
                  <div className="truncate font-medium text-slate-800">{a.kind === 'ward' && !/^ward/i.test(a.name) ? 'Ward ' : ''}{a.name} <span className="text-xs font-normal text-slate-500">{jurName(a.jurisdiction_id)}</span></div>
                  <div className={`text-xs ${a.boundary ? 'text-emerald-700' : 'text-slate-500'}`}>{a.boundary ? 'Boundary set' : 'No boundary'}</div>
                </div>
                <div className="flex shrink-0 gap-1">
                  <button className="btn-secondary !px-2 !py-1 text-xs" onClick={() => onBoundary('area', a.id)}><MapIcon className="h-3.5 w-3.5" /> Boundary</button>
                  <button className="rounded p-1 text-slate-400 hover:bg-red-50 hover:text-red-600" aria-label={`Delete ${a.name}`}
                    onClick={() => window.confirm(`Delete ${a.name}?`) && run(() => api.delete(`/api/admin/geo/areas/${a.id}`), `${a.name} deleted.`)}><Trash2 className="h-4 w-4" /></button>
                </div>
              </li>
            ))}
            {data.areas.length === 0 && <li className="px-4 py-8 text-center text-slate-500">No wards or villages yet. They can come from the Excel import.</li>}
          </ul>
        </div>
      </div>
    </div>
  )
}
