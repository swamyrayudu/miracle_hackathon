import { AlertCircle, AlertTriangle, CheckCircle2, Download, FileSpreadsheet, Info, MapPin, RefreshCw, Save, Upload } from 'lucide-react'
import { useMemo, useRef, useState } from 'react'
import { api, errorMessage } from '../../../lib/api'
import { CATEGORY_LABELS } from '../../../lib/format'

interface Issue { level: 'error' | 'warning' | 'info'; field: string; message: string }
interface ImportRecord {
  id: string
  sheet: string
  row: number
  include: boolean
  kind?: string
  category_resolved?: string
  issues?: Issue[]
  exists?: boolean
  [field: string]: unknown
}
interface SheetInfo { sheet: string; used: boolean; rows: number; header_row?: number; columns?: Record<string, string>; reason?: string }
interface Preview { filename: string; sheets: SheetInfo[]; records: ImportRecord[]; summary: Record<string, number> }
interface SaveResult { saved_rows: number; created: Record<string, number>; offices_without_location: string[] }

const COLUMNS: [string, string, number][] = [
  ['district', 'District', 110], ['local_body', 'Municipality', 120], ['mandal', 'Mandal', 110], ['ward', 'Ward', 80],
  ['village', 'Village', 100], ['department', 'Department', 150], ['category', 'Category', 110], ['office', 'Office name', 190],
  ['address', 'Address', 170], ['phone', 'Phone', 110], ['email', 'Email', 150], ['latitude', 'Latitude', 90], ['longitude', 'Longitude', 90], ['notes', 'Notes', 220],
]
const KIND_LABELS: Record<string, string> = {
  office: 'Office', department: 'Department', district: 'District', local_body: 'Municipality', mandal: 'Mandal', ward: 'Ward', village: 'Village', empty: 'Empty',
}
const CREATED_LABELS: Record<string, [string, string]> = {
  district_created: ['district added', 'districts added'], mandal_created: ['mandal added', 'mandals added'],
  municipality_created: ['municipality added', 'municipalities added'], local_body_created: ['municipality added', 'municipalities added'],
  ward_created: ['ward added', 'wards added'], village_created: ['village added', 'villages added'],
  department_created: ['department added', 'departments added'], department_updated: ['department updated', 'departments updated'],
  office_created: ['office added', 'offices added'], office_updated: ['office updated', 'offices updated'],
  linked_to_district: ['existing town linked to its district', 'existing towns linked to their district'],
  department_matched: ['row matched to an existing department', 'rows matched to existing departments'],
}
const PAGE = 50

export default function ImportPanel({ onSaved, onLocate }: { onSaved: () => void; onLocate: (officeName: string) => void }) {
  const fileRef = useRef<HTMLInputElement>(null)
  const [preview, setPreview] = useState<Preview | null>(null)
  const [busy, setBusy] = useState<'' | 'upload' | 'check' | 'save'>('')
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<SaveResult | null>(null)
  const [filter, setFilter] = useState<'all' | 'problems' | 'errors'>('all')
  const [page, setPage] = useState(0)
  const [dirty, setDirty] = useState(false)

  const upload = async (file: File) => {
    setBusy('upload'); setError(null); setResult(null)
    try {
      const form = new FormData()
      form.append('file', file)
      setPreview(await api.upload<Preview>('/api/admin/geo/import/preview', form))
      setPage(0); setFilter('all'); setDirty(false)
    } catch (e) { setError(errorMessage(e)) } finally { setBusy(''); if (fileRef.current) fileRef.current.value = '' }
  }

  const recheck = async () => {
    if (!preview) return
    setBusy('check'); setError(null)
    try {
      const r = await api.post<{ records: ImportRecord[]; summary: Record<string, number> }>('/api/admin/geo/import/check', { records: preview.records })
      setPreview({ ...preview, ...r }); setDirty(false)
    } catch (e) { setError(errorMessage(e)) } finally { setBusy('') }
  }

  const save = async () => {
    if (!preview) return
    setBusy('save'); setError(null)
    try {
      const r = await api.post<SaveResult>('/api/admin/geo/import/commit', { records: preview.records })
      setResult(r); setPreview(null); onSaved()
    } catch (e) { setError(errorMessage(e)) } finally { setBusy('') }
  }

  const update = (id: string, patch: Partial<ImportRecord>) => {
    if (!preview) return
    setPreview({ ...preview, records: preview.records.map((r) => (r.id === id ? { ...r, ...patch } : r)) })
    setDirty(true)
  }

  const rows = useMemo(() => {
    const all = preview?.records ?? []
    if (filter === 'errors') return all.filter((r) => r.issues?.some((i) => i.level === 'error'))
    if (filter === 'problems') return all.filter((r) => r.issues?.some((i) => i.level !== 'info'))
    return all
  }, [preview, filter])

  const includedErrors = preview?.records.filter((r) => r.include && r.issues?.some((i) => i.level === 'error')).length ?? 0
  const included = preview?.records.filter((r) => r.include).length ?? 0
  const s = preview?.summary ?? {}

  return (
    <div className="space-y-4">
      <div className="card p-5">
        <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-emerald-50 text-emerald-700"><FileSpreadsheet className="h-5 w-5" /></div>
            <div>
              <div className="font-semibold text-slate-900">Upload the district workbook</div>
              <p className="text-sm text-slate-500">Excel (.xlsx) or CSV. Every sheet is read; the columns are recognised from their headings
                (District, Municipality, Mandal, Ward, Department, Office, Address, Phone, Latitude, Longitude…). Nothing is saved until you press Save.</p>
            </div>
          </div>
          <div className="flex shrink-0 gap-2">
            <button className="btn-secondary" onClick={() => api.download('/api/admin/geo/import/template', 'location-department-template.xlsx').catch((e) => setError(errorMessage(e)))}>
              <Download className="h-4 w-4" /> Template
            </button>
            <button className="btn-primary" disabled={busy !== ''} onClick={() => fileRef.current?.click()}>
              <Upload className="h-4 w-4" /> {busy === 'upload' ? 'Reading…' : 'Choose file'}
            </button>
            <input ref={fileRef} type="file" accept=".xlsx,.xlsm,.csv" className="hidden" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
          </div>
        </div>
        {!preview && !result && (
          <div onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) upload(f) }}
            className="mt-4 rounded-lg border-2 border-dashed border-slate-200 p-8 text-center text-sm text-slate-500">
            Drag the Kakinada workbook here, or press <span className="font-medium text-slate-700">Choose file</span>.
          </div>
        )}
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" /> <span>{error}</span>
        </div>
      )}

      {result && (
        <div className="card border-emerald-200 p-5">
          <div className="flex items-center gap-2 font-semibold text-emerald-700"><CheckCircle2 className="h-5 w-5" /> Saved {result.saved_rows} rows</div>
          <ul className="mt-2 flex flex-wrap gap-2 text-sm">
            {Object.entries(result.created).filter(([, n]) => n > 0).map(([k, n]) => (
              <li key={k} className="rounded-full bg-emerald-50 px-3 py-1 text-emerald-800">{n} {CREATED_LABELS[k]?.[n === 1 ? 0 : 1] ?? k.replace(/_/g, ' ')}</li>
            ))}
          </ul>
          <p className="mt-3 text-sm text-slate-600">Imported offices start with <b>routing switched off</b>. Open each one on the map, check its pin,
            mark the location as verified and draw its service area, then switch routing on.</p>
          {result.offices_without_location.length > 0 && (
            <div className="mt-3">
              <div className="text-sm font-medium text-amber-700">{result.offices_without_location.length === 1 ? '1 office has' : `${result.offices_without_location.length} offices have`} no map location in the file:</div>
              <div className="mt-2 flex max-h-40 flex-wrap gap-2 overflow-auto">
                {result.offices_without_location.map((n) => (
                  <button key={n} onClick={() => onLocate(n)} className="inline-flex items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-3 py-1 text-xs text-amber-800 hover:bg-amber-100">
                    <MapPin className="h-3 w-3" /> {n}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {preview && (
        <>
          <div className="card p-4">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="font-medium text-slate-800">{preview.filename}</span>
              <span className="text-slate-400">·</span>
              <span className="rounded-full bg-slate-100 px-2.5 py-0.5">{s.total ?? 0} rows</span>
              {['office', 'department', 'district', 'local_body', 'mandal', 'ward', 'village'].filter((k) => s[k]).map((k) => (
                <span key={k} className="rounded-full bg-blue-50 px-2.5 py-0.5 text-blue-800">{s[k]} {KIND_LABELS[k].toLowerCase()}{s[k] === 1 ? '' : 's'}</span>
              ))}
              {s.errors ? <span className="rounded-full bg-red-50 px-2.5 py-0.5 text-red-700">{s.errors} with errors</span> : null}
              {s.warnings ? <span className="rounded-full bg-amber-50 px-2.5 py-0.5 text-amber-800">{s.warnings} with warnings</span> : null}
              {s.duplicates ? <span className="rounded-full bg-amber-50 px-2.5 py-0.5 text-amber-800">{s.duplicates} duplicates</span> : null}
              {s.shared_pins ? <span className="rounded-full bg-amber-50 px-2.5 py-0.5 text-amber-800">{s.shared_pins} offices share a map pin</span> : null}
              {s.existing ? <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-slate-700">{s.existing} already in the system</span> : null}
            </div>
            <div className="mt-3 grid gap-2 text-xs text-slate-500 md:grid-cols-2">
              {preview.sheets.map((sh) => (
                <div key={sh.sheet} className="rounded-lg bg-slate-50 px-3 py-2">
                  <span className="font-medium text-slate-700">Sheet “{sh.sheet}”</span>{' '}
                  {sh.used ? <>— {sh.rows} rows, headings on row {sh.header_row}: {Object.keys(sh.columns ?? {}).join(', ')}</> : <span className="text-amber-700">— skipped: {sh.reason}</span>}
                </div>
              ))}
            </div>
          </div>

          <div className="card overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-4 py-3">
              <div className="flex gap-1 text-sm">
                {([['all', 'All rows'], ['problems', 'Needs attention'], ['errors', 'Errors only']] as const).map(([k, l]) => (
                  <button key={k} onClick={() => { setFilter(k); setPage(0) }}
                    className={`rounded-lg px-3 py-1.5 ${filter === k ? 'bg-blue-600 text-white' : 'text-slate-600 hover:bg-slate-100'}`}>{l}</button>
                ))}
              </div>
              <div className="flex items-center gap-2">
                {dirty && <span className="text-xs text-amber-700">You changed rows — check again before saving</span>}
                <button className="btn-secondary" disabled={busy !== ''} onClick={recheck}><RefreshCw className={`h-4 w-4 ${busy === 'check' ? 'animate-spin' : ''}`} /> Check again</button>
                <button className="btn-primary" disabled={busy !== '' || includedErrors > 0 || dirty || included === 0} onClick={save}
                  title={includedErrors ? 'Fix or untick the rows with errors first' : undefined}>
                  <Save className="h-4 w-4" /> {busy === 'save' ? 'Saving…' : `Save ${included} rows`}
                </button>
              </div>
            </div>
            {includedErrors > 0 && (
              <div className="border-b border-red-100 bg-red-50 px-4 py-2 text-sm text-red-700">
                {includedErrors} included row{includedErrors === 1 ? ' has' : 's have'} errors. Correct the cells, or untick “Save” for those rows, then press Check again.
              </div>
            )}
            <div className="overflow-x-auto">
              <table className="min-w-full text-xs">
                <thead className="table-head">
                  <tr>
                    <th className="px-2 py-2 text-left">Save</th>
                    <th className="px-2 py-2 text-left">Row</th>
                    <th className="px-2 py-2 text-left">Type</th>
                    {COLUMNS.map(([k, l]) => <th key={k} className="px-2 py-2 text-left">{l}</th>)}
                    <th className="px-2 py-2 text-left" style={{ minWidth: 240 }}>Problems</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {rows.slice(page * PAGE, page * PAGE + PAGE).map((r) => {
                    const err = r.issues?.some((i) => i.level === 'error')
                    const warn = r.issues?.some((i) => i.level === 'warning')
                    const badFields = new Set((r.issues ?? []).filter((i) => i.level !== 'info').map((i) => i.field))
                    return (
                      <tr key={r.id} className={!r.include ? 'opacity-40' : err ? 'bg-red-50/60' : warn ? 'bg-amber-50/50' : ''}>
                        <td className="px-2 py-1"><input type="checkbox" checked={r.include} onChange={(e) => update(r.id, { include: e.target.checked })} aria-label="Save this row" /></td>
                        <td className="whitespace-nowrap px-2 py-1 text-slate-500">{r.sheet} · {r.row}</td>
                        <td className="whitespace-nowrap px-2 py-1">
                          <span className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-700">{KIND_LABELS[r.kind ?? ''] ?? '—'}</span>
                          {r.exists && <span className="ml-1 text-[10px] text-slate-500">exists</span>}
                        </td>
                        {COLUMNS.map(([k, , w]) => (
                          <td key={k} className="px-1 py-1">
                            {k === 'category' ? (
                              <select value={String(r[k] ?? '') || r.category_resolved || ''} onChange={(e) => update(r.id, { category: e.target.value })}
                                className={`w-full rounded border px-1 py-1 ${badFields.has(k) ? 'border-amber-400' : 'border-slate-200'}`} style={{ minWidth: w }}>
                                <option value="">—</option>
                                {Object.entries(CATEGORY_LABELS).filter(([c]) => c !== 'unclassified').map(([c, l]) => <option key={c} value={c}>{l}</option>)}
                              </select>
                            ) : (
                              <input value={String(r[k] ?? '')} onChange={(e) => update(r.id, { [k]: e.target.value })}
                                className={`w-full rounded border px-1.5 py-1 ${badFields.has(k) ? (err ? 'border-red-400 bg-white' : 'border-amber-400 bg-white') : 'border-slate-200'}`}
                                style={{ minWidth: w }} />
                            )}
                          </td>
                        ))}
                        <td className="px-2 py-1">
                          {(r.issues ?? []).map((i, n) => (
                            <div key={n} className={`flex items-start gap-1 ${i.level === 'error' ? 'text-red-700' : i.level === 'warning' ? 'text-amber-700' : 'text-slate-500'}`}>
                              {i.level === 'error' ? <AlertCircle className="mt-0.5 h-3 w-3 shrink-0" /> : i.level === 'warning' ? <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" /> : <Info className="mt-0.5 h-3 w-3 shrink-0" />}
                              <span>{i.message}</span>
                            </div>
                          ))}
                        </td>
                      </tr>
                    )
                  })}
                  {rows.length === 0 && <tr><td colSpan={COLUMNS.length + 4} className="px-4 py-8 text-center text-slate-500">No rows in this view.</td></tr>}
                </tbody>
              </table>
            </div>
            {rows.length > PAGE && (
              <div className="flex items-center justify-between border-t border-slate-100 px-4 py-2 text-sm text-slate-600">
                <span>Rows {page * PAGE + 1}–{Math.min(rows.length, page * PAGE + PAGE)} of {rows.length}</span>
                <div className="flex gap-2">
                  <button className="btn-secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
                  <button className="btn-secondary" disabled={(page + 1) * PAGE >= rows.length} onClick={() => setPage(page + 1)}>Next</button>
                </div>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  )
}
