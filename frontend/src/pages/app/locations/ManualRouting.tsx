import { CheckCircle2, ExternalLink, MapPin, Send } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { EmptyState, ErrorBox, Spinner } from '../../../components/ui'
import { api, errorMessage } from '../../../lib/api'
import { CATEGORY_LABELS, timeAgo } from '../../../lib/format'
import { useApi } from '../../../lib/useApi'
import type { ComplaintSummary } from '../../../lib/types'
import { Notice } from './OfficePanel'
import type { Overview } from './types'

interface Item extends ComplaintSummary {
  reason: string
  suggested_offices: { office_id: number; name: string; routing_enabled: boolean }[]
}

export default function ManualRouting({ data, onRouted, onShowOnMap }: {
  data: Overview
  onRouted: () => void
  onShowOnMap: (lat: number, lng: number, category: string | null) => void
}) {
  const { data: items, error, loading, reload } = useApi(() => api.get<Item[]>('/api/admin/geo/manual-review'), [])
  const [choice, setChoice] = useState<Record<number, string>>({})
  const [msg, setMsg] = useState<{ tone: 'ok' | 'error'; text: string } | null>(null)

  if (loading) return <Spinner />
  if (error) return <ErrorBox message={error} onRetry={reload} />

  const send = async (c: Item) => {
    const v = choice[c.id] ?? (c.suggested_offices[0] ? `o:${c.suggested_offices[0].office_id}` : '')
    if (!v) { setMsg({ tone: 'error', text: `Choose an office or department for ${c.tracking_code}` }); return }
    const [kind, id] = v.split(':')
    try {
      await api.post(`/api/admin/geo/complaints/${c.id}/route`, kind === 'o' ? { office_id: Number(id) } : { department_id: Number(id) })
      setMsg({ tone: 'ok', text: `${c.tracking_code} sent. The citizen's tracking page now shows the department.` })
      reload(true); onRouted()
    } catch (e) { setMsg({ tone: 'error', text: errorMessage(e) }) }
  }

  return (
    <div className="space-y-4">
      <Notice tone="info">These complaints could not be matched to an office automatically: their location is outside every switched-on service area,
        or no department of that type covers the place. Choose who should handle each one. Drawing the missing service areas stops this happening again.</Notice>
      {msg && <Notice tone={msg.tone}>{msg.text}</Notice>}
      {!items?.length ? (
        <div className="card p-6"><EmptyState title="Nothing waiting" hint="Every open complaint has been routed to an office or department." /></div>
      ) : (
        <div className="space-y-3">
          {items.map((c) => {
            const offices = data.offices.filter((o) => !c.category || o.category === c.category)
            const depts = data.departments.filter((d) => !c.category || d.category === c.category)
            const suggested = new Set(c.suggested_offices.map((s) => s.office_id))
            const value = choice[c.id] ?? (c.suggested_offices[0] ? `o:${c.suggested_offices[0].office_id}` : '')
            return (
              <div key={c.id} className="card p-4">
                <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2 text-sm">
                      <Link to={`/app/complaints/${c.id}`} className="font-mono font-semibold text-blue-700 hover:underline">{c.tracking_code}</Link>
                      <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs">{CATEGORY_LABELS[c.category ?? 'unclassified']}</span>
                      <span className="text-xs text-slate-500">{timeAgo(c.created_at)}</span>
                    </div>
                    <div className="mt-1 font-medium text-slate-900">{c.title}</div>
                    <div className="text-sm text-slate-500">{[c.location_info?.ward, c.location_info?.municipality, c.location_info?.mandal, c.location_info?.district].filter(Boolean).join(', ') || c.address || 'Location not recognised'}</div>
                    {c.reason && <div className="mt-1 text-xs text-amber-700">{c.reason}</div>}
                  </div>
                  <div className="flex shrink-0 flex-col gap-2 sm:flex-row sm:items-center">
                    {c.latitude !== null && c.longitude !== null && (
                      <button className="btn-secondary" onClick={() => onShowOnMap(c.latitude!, c.longitude!, c.category)}><MapPin className="h-4 w-4" /> Map</button>
                    )}
                    <select className="input sm:w-72" value={value} onChange={(e) => setChoice({ ...choice, [c.id]: e.target.value })} aria-label={`Route ${c.tracking_code} to`}>
                      <option value="">Send to…</option>
                      {offices.length > 0 && <optgroup label="Offices">
                        {offices.sort((a, b) => Number(suggested.has(b.id)) - Number(suggested.has(a.id))).map((o) => (
                          <option key={o.id} value={`o:${o.id}`}>{suggested.has(o.id) ? '★ ' : ''}{o.name}</option>
                        ))}
                      </optgroup>}
                      <optgroup label="Whole department">
                        {depts.map((d) => <option key={d.id} value={`d:${d.id}`}>{d.name} — {d.jurisdiction_name}</option>)}
                      </optgroup>
                    </select>
                    <button className="btn-primary" onClick={() => send(c)}><Send className="h-4 w-4" /> Send</button>
                    <Link to={`/app/complaints/${c.id}`} className="btn-secondary" aria-label="Open complaint"><ExternalLink className="h-4 w-4" /></Link>
                  </div>
                </div>
                {c.suggested_offices.length > 0 && (
                  <div className="mt-2 flex items-center gap-1 text-xs text-emerald-700"><CheckCircle2 className="h-3.5 w-3.5" />
                    ★ Its location is inside the service area of {c.suggested_offices.map((s) => s.name + (s.routing_enabled ? '' : ' (routing off)')).join(', ')}.</div>
                )}
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
