import { Building, CheckCircle2, Crosshair, FileSpreadsheet, Inbox, Map as MapIcon, MapPin, Plus, Route, Search, ShieldCheck, Undo2, X } from 'lucide-react'
import { useMemo, useState } from 'react'
import { ErrorBox, PageHeader, Spinner, StatCard } from '../../components/ui'
import { api, errorMessage } from '../../lib/api'
import { CATEGORY_COLORS } from '../../lib/format'
import { useApi } from '../../lib/useApi'
import GeoMap, { type FlyTarget, type MapMode } from './locations/GeoMap'
import { bounds, outerRing, polygonFrom, type LatLng } from './locations/geo'
import ImportPanel from './locations/ImportPanel'
import ManualRouting from './locations/ManualRouting'
import OfficePanel, { BoundaryControls, Notice } from './locations/OfficePanel'
import PlacesPanel from './locations/PlacesPanel'
import type { DraftOffice, Geometry, GeoOffice, Overview, TestRouteResult } from './locations/types'

type Tab = 'map' | 'import' | 'places' | 'routing'
interface SearchHit { type: 'jurisdiction' | 'area' | 'office' | 'place' | 'notice'; id: number | null; label: string; lat: number | null; lng: number | null }
interface BoundaryDraft { kind: 'jurisdiction' | 'area'; id: number; name: string; detail: string; geometry: Geometry | null; parent_id: number | null }

const newDraft = (lat: number | null = null, lng: number | null = null): DraftOffice => ({
  id: null, department_id: '', name: '', code: '', address: '', phone: '', email: '', latitude: lat, longitude: lng,
  service_area: null, location_verified: false, routing_enabled: false, notes: '',
})
const draftFrom = (o: GeoOffice): DraftOffice => ({
  id: o.id, department_id: o.department_id, name: o.name, code: o.code, address: o.address, phone: o.phone, email: o.email,
  latitude: o.latitude, longitude: o.longitude, service_area: o.service_area, location_verified: o.location_verified,
  routing_enabled: o.routing_enabled, notes: o.notes,
})
const STATUS_TEXT: Record<string, string> = {
  office: 'Goes to the office', department: 'Goes to the whole department (no office routing set up for this type here yet)',
  manual_review: 'Goes to the administrator for manual routing',
}

export default function LocationManagement() {
  const { data, error, loading, reload } = useApi(() => api.get<Overview>('/api/admin/geo/overview'), [])
  const [tab, setTab] = useState<Tab>('map')
  const [mode, setMode] = useState<MapMode>('view')
  const [draft, setDraft] = useState<DraftOffice | null>(null)
  const [boundary, setBoundary] = useState<BoundaryDraft | null>(null)
  const [drawPoints, setDrawPoints] = useState<LatLng[]>([])
  const [fly, setFly] = useState<FlyTarget | null>(null)
  const [hidden, setHidden] = useState<Set<string>>(new Set())
  const [notice, setNotice] = useState<{ tone: 'ok' | 'error' | 'info'; text: string } | null>(null)
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<SearchHit[] | null>(null)
  const [testCategory, setTestCategory] = useState('electricity')
  const [testPoint, setTestPoint] = useState<LatLng | null>(null)
  const [testResult, setTestResult] = useState<TestRouteResult | null>(null)
  const [boundaryBusy, setBoundaryBusy] = useState(false)

  const offices = useMemo(() => (data?.offices ?? []).filter((o) => !hidden.has(o.category)), [data, hidden])
  const office = draft?.id ? data?.offices.find((o) => o.id === draft.id) ?? null : null
  const draftDept = data?.departments.find((d) => d.id === draft?.department_id)
  const flyTo = (t: Omit<FlyTarget, 'key'>) => setFly({ ...t, key: Date.now() })

  if (loading && !data) return <Spinner label="Loading locations and offices…" />
  if (error && !data) return <ErrorBox message={error} onRetry={reload} />
  if (!data) return null
  const s = data.stats
  const jurName = (id: number) => data.jurisdictions.find((j) => j.id === id)?.name ?? '—'

  const closePanel = () => { setDraft(null); setBoundary(null); setMode('view'); setDrawPoints([]) }

  const selectOffice = (id: number, placeNow = false) => {
    const o = data.offices.find((x) => x.id === id)
    if (!o) return
    setBoundary(null); setDrawPoints([]); setTestResult(null); setTestPoint(null)
    setDraft(draftFrom(o)); setTab('map')
    setMode(placeNow || o.latitude === null ? 'place-office' : 'view')
    const b = bounds(o.service_area)
    if (b) flyTo({ bounds: b })
    else if (o.latitude !== null) flyTo({ center: [o.latitude, o.longitude!], zoom: 16 })
    if (o.latitude === null) setNotice({ tone: 'info', text: `${o.name} has no location yet. Click its exact spot on the map.` })
  }

  const selectBoundary = (kind: 'jurisdiction' | 'area', id: number) => {
    setDraft(null); setDrawPoints([]); setMode('view'); setTab('map')
    if (kind === 'jurisdiction') {
      const j = data.jurisdictions.find((x) => x.id === id)!
      setBoundary({ kind, id, name: j.name, detail: `${j.body_type}${j.district && j.district !== j.name ? ` · ${j.district} district` : ''}`, geometry: j.boundary, parent_id: j.parent_id })
      const b = bounds(j.boundary)
      if (b) flyTo({ bounds: b })
      else if (j.center_lat !== null) flyTo({ center: [j.center_lat, j.center_lng!], zoom: 13 })
    } else {
      const a = data.areas.find((x) => x.id === id)!
      setBoundary({ kind, id, name: a.kind === 'ward' && !/^ward/i.test(a.name) ? `Ward ${a.name}` : a.name, detail: `${a.kind === 'ward' ? 'Ward' : 'Village'} · ${a.jurisdiction_id ? jurName(a.jurisdiction_id) : ''}`, geometry: a.boundary, parent_id: a.jurisdiction_id })
      const b = bounds(a.boundary)
      if (b) flyTo({ bounds: b })
    }
  }

  const runTest = async (lat: number, lng: number, category = testCategory) => {
    setTestPoint([lat, lng]); setTestResult(null)
    try { setTestResult(await api.post<TestRouteResult>('/api/admin/geo/test-route', { lat, lng, category })) }
    catch (e) { setNotice({ tone: 'error', text: errorMessage(e) }) }
  }

  const onMapClick = (lat: number, lng: number) => {
    if (mode === 'draw') setDrawPoints([...drawPoints, [lat, lng]])
    else if (mode === 'add-office') { setBoundary(null); setDraft(newDraft(lat, lng)); setMode('view') }
    else if (mode === 'place-office' && draft) { setDraft({ ...draft, latitude: lat, longitude: lng, location_verified: false }); setMode('view'); setNotice(null) }
    else if (mode === 'test') runTest(lat, lng)
  }

  const startDraw = (edit: boolean, geometry: Geometry | null) => {
    const ring = edit ? outerRing(geometry) : null
    if (edit && !ring) setNotice({ tone: 'info', text: 'This boundary has several parts or holes. Redraw it, or upload a corrected file.' })
    setDrawPoints(ring ?? []); setMode('draw')
  }

  const finishDraw = () => {
    if (drawPoints.length < 3) { setNotice({ tone: 'error', text: 'A boundary needs at least 3 points.' }); return }
    const g = polygonFrom(drawPoints)
    if (draft) setDraft({ ...draft, service_area: g })
    else if (boundary) setBoundary({ ...boundary, geometry: g })
    setDrawPoints([]); setMode('view')
    setNotice({ tone: 'info', text: 'Shape ready. Press Save to keep it.' })
  }

  const saveBoundary = async () => {
    if (!boundary) return
    setBoundaryBusy(true)
    try {
      await api.patch(`/api/admin/geo/${boundary.kind === 'jurisdiction' ? 'jurisdictions' : 'areas'}/${boundary.id}`, boundary.kind === 'jurisdiction' ? { boundary: boundary.geometry, parent_id: boundary.parent_id } : { boundary: boundary.geometry, jurisdiction_id: boundary.parent_id })
      setNotice({ tone: 'ok', text: `${boundary.name} saved.` }); setBoundary(null); reload(true)
    } catch (e) { setNotice({ tone: 'error', text: errorMessage(e) }) } finally { setBoundaryBusy(false) }
  }

  const search = async () => {
    if (q.trim().length < 2) return
    try { setHits(await api.get<SearchHit[]>('/api/admin/geo/search', { q })) } catch (e) { setNotice({ tone: 'error', text: errorMessage(e) }) }
  }
  const pickHit = (h: SearchHit) => {
    setHits(null)
    if (h.type === 'office' && h.id) selectOffice(h.id)
    else if ((h.type === 'jurisdiction' || h.type === 'area') && h.id) selectBoundary(h.type, h.id)
    else if (h.lat !== null && h.lng !== null) flyTo({ center: [h.lat, h.lng], zoom: 17 })
  }

  const attention = {
    noLocation: data.offices.filter((o) => o.latitude === null),
    unverified: data.offices.filter((o) => o.latitude !== null && !o.location_verified),
    noArea: data.offices.filter((o) => o.location_verified && !o.service_area),
    ready: data.offices.filter((o) => o.location_verified && o.service_area && !o.routing_enabled),
  }

  const tabs: [Tab, string, typeof MapIcon, number?][] = [
    ['map', 'Map & offices', MapIcon], ['import', 'Import from Excel', FileSpreadsheet], ['places', 'Departments & places', Building],
    ['routing', 'Needs routing', Inbox, s.manual_review],
  ]

  return (
    <div className="space-y-5">
      <PageHeader title="Locations & Departments"
        subtitle="Set up where each government office works, so every complaint reaches the office responsible for that exact place." />

      <div className="grid grid-cols-2 gap-3 2xl:grid-cols-4">
        <StatCard label="Offices" value={s.offices} icon={<Building className="h-5 w-5" />} hint={`${s.offices_located} on the map`} />
        <StatCard label="Locations verified" value={s.offices_verified} icon={<ShieldCheck className="h-5 w-5" />} tone="green" hint={`of ${s.offices}`} />
        <StatCard label="Routing switched on" value={s.offices_routing} icon={<Route className="h-5 w-5" />} tone="violet" hint={`${s.offices_with_area} have a service area`} />
        <StatCard label="Needs manual routing" value={s.manual_review} icon={<Inbox className="h-5 w-5" />} tone={s.manual_review ? 'amber' : 'green'} />
      </div>

      <div className="flex gap-1 overflow-x-auto overflow-y-hidden border-b border-slate-200">
        {tabs.map(([k, label, Icon, n]) => (
          <button key={k} onClick={() => setTab(k)}
            className={`-mb-px flex shrink-0 items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-medium ${tab === k ? 'border-blue-600 text-blue-700' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>
            <Icon className="h-4 w-4" /> {label}
            {n ? <span className="rounded-full bg-amber-500 px-1.5 text-[11px] font-semibold text-white">{n}</span> : null}
          </button>
        ))}
      </div>

      {notice && tab === 'map' && (
        <div className="flex items-start justify-between gap-2">
          <div className="flex-1"><Notice tone={notice.tone}>{notice.text}</Notice></div>
          <button onClick={() => setNotice(null)} className="mt-1 rounded p-1 text-slate-400 hover:bg-slate-100" aria-label="Dismiss"><X className="h-4 w-4" /></button>
        </div>
      )}

      {tab === 'map' && (
        <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_380px]">
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative min-w-[220px] flex-1">
                <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                <input className="input !pl-9" placeholder="Search a place, municipality, ward or office…" value={q}
                  onChange={(e) => { setQ(e.target.value); if (!e.target.value) setHits(null) }} onKeyDown={(e) => e.key === 'Enter' && search()} />
                {hits && (
                  <div className="absolute z-[1000] mt-1 max-h-72 w-full overflow-auto rounded-lg border border-slate-200 bg-white shadow-lg">
                    {hits.length === 0 && <div className="px-3 py-2 text-sm text-slate-500">No matches</div>}
                    {hits.map((h, i) => (
                      <button key={i} disabled={h.type === 'notice'} onClick={() => pickHit(h)} className="block w-full px-3 py-2 text-left text-sm hover:bg-slate-50 disabled:text-slate-400">
                        <span className="mr-2 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] uppercase text-slate-500">{h.type === 'jurisdiction' ? 'local body' : h.type}</span>{h.label}
                      </button>
                    ))}
                  </div>
                )}
              </div>
              <select className="input !w-auto" value="" onChange={(e) => e.target.value && selectBoundary('jurisdiction', Number(e.target.value))} aria-label="Go to a local body">
                <option value="">Go to…</option>
                {data.jurisdictions.map((j) => <option key={j.id} value={j.id}>{j.name} ({j.body_type})</option>)}
              </select>
              <button className={mode === 'add-office' ? 'btn-primary' : 'btn-secondary'} onClick={() => { setMode(mode === 'add-office' ? 'view' : 'add-office'); setTestResult(null) }} disabled={mode === 'draw'}>
                <Plus className="h-4 w-4" /> {mode === 'add-office' ? 'Click the office location…' : 'Add office'}
              </button>
              <button className={mode === 'test' ? 'btn-primary' : 'btn-secondary'} disabled={mode === 'draw'}
                onClick={() => { if (mode === 'test') { setMode('view'); setTestPoint(null); setTestResult(null) } else { closePanel(); setMode('test') } }}>
                <Crosshair className="h-4 w-4" /> {mode === 'test' ? 'Stop testing' : 'Test routing'}
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              <span className="text-slate-500">Show:</span>
              {data.categories.map((c) => {
                const off = hidden.has(c.key)
                return (
                  <button key={c.key} onClick={() => { const n = new Set(hidden); if (off) n.delete(c.key); else n.add(c.key); setHidden(n) }}
                    className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 ${off ? 'border-slate-200 text-slate-400' : 'border-slate-300 bg-white text-slate-700'}`}>
                    <span className="h-2.5 w-2.5 rounded-full" style={{ background: off ? '#cbd5e1' : CATEGORY_COLORS[c.key] }} /> {c.label}
                  </button>
                )
              })}
              <span className="ml-2 text-slate-400">Hollow pin = location not verified · dashed area = routing off</span>
            </div>

            {mode === 'draw' && (
              <div className="flex flex-wrap items-center gap-2 rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-sm text-blue-900">
                <PenHint /> <span className="flex-1">Click on the map to add corner points ({drawPoints.length} so far). Drag a point to move it, right-click a point to remove it.</span>
                <button className="btn-secondary !py-1 text-xs" disabled={!drawPoints.length} onClick={() => setDrawPoints(drawPoints.slice(0, -1))}><Undo2 className="h-3.5 w-3.5" /> Undo</button>
                <button className="btn-primary !py-1 text-xs" disabled={drawPoints.length < 3} onClick={finishDraw}><CheckCircle2 className="h-3.5 w-3.5" /> Finish shape</button>
                <button className="btn-secondary !py-1 text-xs" onClick={() => { setMode('view'); setDrawPoints([]) }}>Cancel</button>
              </div>
            )}
            {mode === 'test' && (
              <div className="flex flex-wrap items-center gap-2 rounded-lg border border-yellow-300 bg-yellow-50 px-3 py-2 text-sm text-yellow-900">
                <span>Complaint type:</span>
                <select className="input !w-auto !py-1" value={testCategory} onChange={(e) => { setTestCategory(e.target.value); if (testPoint) runTest(testPoint[0], testPoint[1], e.target.value) }}>
                  {data.categories.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
                </select>
                <span>then click anywhere on the map to see where such a complaint would go.</span>
              </div>
            )}

            <GeoMap jurisdictions={data.jurisdictions} areas={data.areas} offices={offices} mode={mode}
              selectedOfficeId={draft?.id ?? null}
              selectedBoundary={boundary ? { kind: boundary.kind, id: boundary.id } : null}
              draftPosition={draft && draft.latitude !== null ? [draft.latitude, draft.longitude!] : null}
              draftGeometry={draft ? draft.service_area : boundary?.geometry ?? null}
              draftColor={draft ? CATEGORY_COLORS[draftDept?.category ?? ''] ?? '#1d4ed8' : '#1d4ed8'}
              drawPoints={drawPoints} testPoint={testPoint} fly={fly} height="max(480px, calc(100vh - 330px))"
              onMapClick={onMapClick} onSelectOffice={(id) => selectOffice(id)}
              onDraftMove={(lat, lng) => draft && setDraft({ ...draft, latitude: lat, longitude: lng })}
              onDrawPointsChange={setDrawPoints} />
          </div>

          <aside className="card h-fit p-4 xl:sticky xl:top-4 xl:max-h-[calc(100vh-2rem)] xl:overflow-auto">
            {draft ? (
              <OfficePanel draft={draft} office={office} departments={data.departments} officers={data.officers} jurisdictionName={jurName}
                drawing={mode === 'draw'} placing={mode === 'place-office'}
                onChange={(p) => setDraft({ ...draft, ...p })}
                onStartDraw={(edit) => startDraw(edit, draft.service_area)}
                onPlace={() => setMode(mode === 'place-office' ? 'view' : 'place-office')}
                onSaved={(id, m) => { setNotice({ tone: 'ok', text: m }); reload(true).then(() => undefined); setDraft((d) => (d ? { ...d, id } : d)); setMode('view') }}
                onDeleted={(m) => { setNotice({ tone: 'ok', text: m }); closePanel(); reload(true) }}
                onClose={closePanel} />
            ) : boundary ? (
              <div className="space-y-4">
                <div className="flex items-start justify-between">
                  <div><div className="text-xs font-medium uppercase tracking-wide text-blue-700">{boundary.detail}</div>
                    <h3 className="text-lg font-semibold text-slate-900">{boundary.name}</h3></div>
                  <button onClick={closePanel} className="rounded-lg p-1 text-slate-400 hover:bg-slate-100" aria-label="Close"><X className="h-5 w-5" /></button>
                </div>
                <p className="text-sm text-slate-500">The boundary decides which {boundary.kind === 'jurisdiction' ? 'district, municipality or mandal' : 'ward or village'} a complaint is in.
                  Office service areas decide which office handles it.</p>
                <div>
                  <label className="label" htmlFor="b-parent">{boundary.kind === 'jurisdiction' ? 'Part of' : 'In local body'}</label>
                  <select id="b-parent" className="input" value={boundary.parent_id ?? ''} onChange={(e) => setBoundary({ ...boundary, parent_id: e.target.value ? Number(e.target.value) : null })}>
                    <option value="">{boundary.kind === 'jurisdiction' ? 'Nothing (top level)' : 'Choose…'}</option>
                    {data.jurisdictions.filter((j) => boundary.kind === 'area' || j.id !== boundary.id).map((j) => <option key={j.id} value={j.id}>{j.name} ({j.body_type})</option>)}
                  </select>
                  {boundary.kind === 'jurisdiction' && <p className="mt-1 text-xs text-slate-500">Departments of the parent (for example the district) also cover complaints in this place.</p>}
                </div>
                <BoundaryControls geometry={boundary.geometry} drawing={mode === 'draw'} label="Boundary"
                  onDraw={() => startDraw(false, boundary.geometry)} onEdit={() => startDraw(true, boundary.geometry)}
                  onClear={() => setBoundary({ ...boundary, geometry: null })} onUpload={(g) => setBoundary({ ...boundary, geometry: g })}
                  onError={(m) => setNotice({ tone: 'error', text: m })} />
                {boundary.kind === 'jurisdiction' && (
                  <div>
                    <div className="label">Offices of its departments</div>
                    <ul className="space-y-1 text-sm">
                      {data.offices.filter((o) => o.jurisdiction_id === boundary.id).map((o) => (
                        <li key={o.id}><button className="text-left text-blue-700 hover:underline" onClick={() => selectOffice(o.id)}>{o.name}</button></li>
                      ))}
                      {!data.offices.some((o) => o.jurisdiction_id === boundary.id) && <li className="text-xs text-slate-500">None yet.</li>}
                    </ul>
                  </div>
                )}
                <button className="btn-primary w-full" disabled={boundaryBusy || mode === 'draw'} onClick={saveBoundary}>{boundaryBusy ? 'Saving…' : 'Save'}</button>
              </div>
            ) : mode === 'test' ? (
              <TestPanel result={testResult} point={testPoint} onOffice={(id) => { setMode('view'); setTestPoint(null); setTestResult(null); selectOffice(id) }} />
            ) : (
              <div className="space-y-4">
                <div>
                  <h3 className="font-semibold text-slate-900">How to set up an office</h3>
                  <ol className="mt-2 list-decimal space-y-1 pl-5 text-sm text-slate-600">
                    <li>Import the workbook, or press <b>Add office</b> and click its location.</li>
                    <li>Check the pin is at the real office and tick <b>Location verified</b>.</li>
                    <li>Draw or upload its <b>service area</b> — the area it officially covers.</li>
                    <li>Switch <b>Automatic routing</b> on and save.</li>
                  </ol>
                  <p className="mt-2 text-xs text-slate-500">Complaints are matched by service area, never just by the nearest office. A complaint outside every service area comes to you under <b>Needs routing</b>.</p>
                </div>
                <AttentionList title="No location yet" tone="red" items={attention.noLocation} onPick={(id) => selectOffice(id, true)} />
                <AttentionList title="Location not verified" tone="amber" items={attention.unverified} onPick={selectOffice} />
                <AttentionList title="Verified, but no service area" tone="amber" items={attention.noArea} onPick={selectOffice} />
                <AttentionList title="Ready — routing can be switched on" tone="green" items={attention.ready} onPick={selectOffice} />
                {data.offices.length === 0 && <Notice tone="info">No offices yet. Start with <b>Import from Excel</b>.</Notice>}
              </div>
            )}
          </aside>
        </div>
      )}

      {tab === 'import' && (
        <ImportPanel onSaved={() => reload(true)} onLocate={(name) => {
          const o = data.offices.find((x) => x.name === name)
          if (o) selectOffice(o.id, true)
          else reload(true).then(() => setTab('map'))
        }} />
      )}
      {tab === 'places' && <PlacesPanel data={data} onChanged={() => reload(true)} onBoundary={selectBoundary} />}
      {tab === 'routing' && (
        <ManualRouting data={data} onRouted={() => reload(true)} onShowOnMap={(lat, lng, category) => {
          closePanel(); setTab('map'); setMode('test')
          const cat = category ?? testCategory
          setTestCategory(cat); flyTo({ center: [lat, lng], zoom: 16 }); runTest(lat, lng, cat)
        }} />
      )}
    </div>
  )
}

function PenHint() {
  return <MapPin className="h-4 w-4 shrink-0" />
}

function AttentionList({ title, tone, items, onPick }: { title: string; tone: 'red' | 'amber' | 'green'; items: GeoOffice[]; onPick: (id: number) => void }) {
  const [all, setAll] = useState(false)
  if (!items.length) return null
  const color = { red: 'text-red-700 bg-red-50', amber: 'text-amber-800 bg-amber-50', green: 'text-emerald-800 bg-emerald-50' }[tone]
  return (
    <div>
      <div className="mb-1 flex items-center justify-between text-sm font-medium text-slate-800">
        {title} <span className={`rounded-full px-2 text-xs ${color}`}>{items.length}</span>
      </div>
      <ul className="space-y-0.5">
        {(all ? items : items.slice(0, 6)).map((o) => (
          <li key={o.id}>
            <button onClick={() => onPick(o.id)} className="flex w-full items-center gap-2 rounded px-2 py-1 text-left text-sm hover:bg-slate-50">
              <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: CATEGORY_COLORS[o.category] }} />
              <span className="truncate">{o.name}</span>
            </button>
          </li>
        ))}
      </ul>
      {items.length > 6 && <button className="px-2 text-xs text-blue-700 hover:underline" onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show all ${items.length}`}</button>}
    </div>
  )
}

function TestPanel({ result, point, onOffice }: { result: TestRouteResult | null; point: LatLng | null; onOffice: (id: number) => void }) {
  if (!point) return <div className="text-sm text-slate-600">Choose a complaint type above, then click a spot on the map. You will see which office would receive a complaint from there, and why.</div>
  if (!result) return <Spinner label="Checking…" />
  const tone = result.status === 'office' ? 'ok' : result.status === 'department' ? 'info' : 'error'
  return (
    <div className="space-y-3">
      <h3 className="font-semibold text-slate-900">Routing test</h3>
      <div className="text-xs text-slate-500">{point[0].toFixed(5)}, {point[1].toFixed(5)}</div>
      <Notice tone={tone as 'ok' | 'info' | 'error'}><b>{STATUS_TEXT[result.status]}</b>
        {result.office && <div className="mt-1">{result.office.name}</div>}
        {!result.office && result.department && <div className="mt-1">{result.department.name}</div>}
      </Notice>
      <p className="text-sm text-slate-600">{result.reason}</p>
      {Object.keys(result.location).length > 0 && (
        <div className="text-sm"><div className="label">Recognised location</div>
          {Object.entries(result.location).map(([k, v]) => <div key={k}><span className="capitalize text-slate-500">{k}:</span> {v}</div>)}</div>
      )}
      {result.candidates.length > 0 && (
        <div className="text-sm"><div className="label">Offices considered</div>
          <ul className="space-y-1">{result.candidates.map((c) => (
            <li key={c.office_id} className="flex items-center justify-between gap-2">
              <button className="truncate text-left text-blue-700 hover:underline" onClick={() => onOffice(c.office_id)}>{c.office_name}</button>
              <span className={`shrink-0 text-xs ${c.inside_service_area ? 'text-emerald-700' : 'text-slate-500'}`}>
                {c.inside_service_area ? 'inside its area' : 'outside its area'}{c.distance_km !== null ? ` · ${c.distance_km} km` : ''}</span>
            </li>))}</ul>
        </div>
      )}
    </div>
  )
}
