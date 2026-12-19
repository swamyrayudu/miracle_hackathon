import { Bot, Building2, CalendarClock, Loader2, MapPin, Search } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { LocationMap } from '../../components/MapView'
import PublicShell from '../../components/PublicShell'
import { CategoryBadge, ErrorBox, PriorityBadge, StatusBadge } from '../../components/ui'
import { api, errorMessage } from '../../lib/api'
import { dueLabel, fmtDate } from '../../lib/format'

interface TrackResult {
  tracking_code: string; status: string; ai_status: string; title: string; description: string; category: string | null
  category_label: string; priority: string; jurisdiction: string | null; department: string | null; department_code: string | null
  latitude: number | null; longitude: number | null; address: string; landmark: string; created_at: string; sla_due_at: string | null
  closed_at: string | null; duplicate_of: string | null; ai_summary: string | null
  evidence: { id: number; kind: string; url: string }[]
  tasks: { title: string; department: string; status: string; due_at: string | null; completed_at: string | null }[]
  timeline: { title: string; message: string; created_at: string }[]
  office?: { name: string; address: string } | null
  area?: Record<string, string> | null
  progress?: { key: string; label: string; done: boolean; at: string | null; current?: boolean }[]
}


export default function Track() {
  const params = useParams()
  const navigate = useNavigate()
  const [code, setCode] = useState(params.code ?? '')
  const [phone, setPhone] = useState('')
  const [data, setData] = useState<TrackResult | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = async (c = code, p = phone, silent = false) => {
    if (!silent) { setLoading(true); setError(null) }
    try {
      setData(await api.get<TrackResult>(`/api/public/complaints/${encodeURIComponent(c.trim().toUpperCase())}`, { phone: p }))
    } catch (e) {
      if (!silent) { setError(errorMessage(e)); setData(null) }
    } finally {
      setLoading(false)
    }
  }

  // Keep the page live: every 30 s while the complaint is open (any department update shows up here).
  useEffect(() => {
    if (!data || ['closed', 'rejected', 'duplicate'].includes(data.status)) return
    const t = setInterval(() => load(data.tracking_code, phone, true), 30000)
    return () => clearInterval(t)
  }, [data?.tracking_code, data?.status]) // eslint-disable-line react-hooks/exhaustive-deps

  // While the AI agents are still running, refresh every few seconds.
  useEffect(() => {
    if (!data || !['pending', 'processing'].includes(data.ai_status)) return
    const t = setTimeout(() => load(data.tracking_code, phone, true), 3000)
    return () => clearTimeout(t)
  }, [data]) // eslint-disable-line react-hooks/exhaustive-deps

  const submit = (e: FormEvent) => {
    e.preventDefault()
    navigate(`/track/${code.trim().toUpperCase()}`, { replace: true })
    load()
  }

  const terminal = data && ['rejected', 'duplicate'].includes(data.status)

  return (
    <PublicShell>
      <div className="mx-auto max-w-3xl space-y-5 px-4 py-8">
        <h1 className="text-2xl font-semibold text-slate-900">Track your complaint</h1>
        <form onSubmit={submit} className="card grid gap-3 p-5 sm:grid-cols-[1fr_180px_auto] sm:items-end">
          <div>
            <label className="label" htmlFor="code">Tracking code</label>
            <input id="code" className="input font-mono uppercase" placeholder="GRV-XXXXXXXX" required value={code} onChange={(e) => setCode(e.target.value)} />
          </div>
          <div>
            <label className="label" htmlFor="ph">Last 4 digits of mobile</label>
            <input id="ph" className="input" inputMode="numeric" required minLength={4} value={phone} onChange={(e) => setPhone(e.target.value)} />
          </div>
          <button className="btn-primary" disabled={loading}>{loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />} Track</button>
        </form>
        {error && <ErrorBox message={error} />}

        {data && (
          <>
            <div className="card p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="font-mono text-sm text-slate-500">{data.tracking_code}</div>
                  <h2 className="mt-1 text-lg font-semibold text-slate-900">{data.title || 'Complaint'}</h2>
                  <div className="mt-2 flex flex-wrap gap-2"><StatusBadge status={data.status} /><CategoryBadge category={data.category} /><PriorityBadge priority={data.priority} /></div>
                </div>
                <div className="text-right text-xs text-slate-500">Filed {fmtDate(data.created_at)}</div>
              </div>

              {data.ai_status !== 'completed' && data.ai_status !== 'failed' && (
                <div className="mt-4 flex items-center gap-2 rounded-lg bg-violet-50 px-3 py-2 text-sm text-violet-700">
                  <Loader2 className="h-4 w-4 animate-spin" /> AI agents are analysing your complaint…
                </div>
              )}

              {!terminal ? (
                <ol className="mt-6 grid gap-3 sm:grid-cols-8 sm:gap-1">
                  {(data.progress ?? []).map((st) => (
                    <li key={st.key} className="flex items-center gap-3 sm:block sm:text-center">
                      <div className={`h-3 w-3 shrink-0 rounded-full sm:mx-auto sm:h-2 sm:w-full ${st.done ? 'bg-blue-600' : st.current ? 'bg-blue-300 animate-pulse' : 'bg-slate-200'}`} />
                      <div>
                        <div className={`text-sm sm:mt-2 sm:text-[11px] sm:leading-tight ${st.done ? 'font-medium text-blue-700' : st.current ? 'text-blue-600' : 'text-slate-400'}`}>{st.label}</div>
                        {st.at && <div className="text-[11px] text-slate-400 sm:text-[10px]">{fmtDate(st.at, false)}</div>}
                      </div>
                    </li>
                  ))}
                </ol>
              ) : (
                <div className="mt-4 rounded-lg bg-slate-50 p-3 text-sm text-slate-600">
                  {data.status === 'duplicate' ? `This issue was already reported as ${data.duplicate_of}. It will be resolved under that complaint.` : 'This complaint was not taken up. See the timeline for the reason.'}
                </div>
              )}

              <div className="mt-6 grid gap-4 text-sm sm:grid-cols-3">
                <div className="flex gap-2"><MapPin className="h-4 w-4 shrink-0 text-slate-400" /><div><div className="text-slate-400">Local body</div>{data.jurisdiction ?? 'Being identified'}{data.area && (data.area.ward || data.area.village || data.area.mandal) && <span className="block text-xs text-slate-500">{[data.area.ward && (/^ward/i.test(data.area.ward) ? data.area.ward : `Ward ${data.area.ward}`), data.area.village, data.area.mandal && `${data.area.mandal} mandal`].filter(Boolean).join(' · ')}</span>}</div></div>
                <div className="flex gap-2"><Building2 className="h-4 w-4 shrink-0 text-slate-400" /><div><div className="text-slate-400">Department</div>{data.department ?? 'Being identified'}
                  {data.office && <div className="mt-1 text-slate-700">{data.office.name}{data.office.address && <span className="block text-xs text-slate-500">{data.office.address}</span>}</div>}</div></div>
                <div className="flex gap-2"><CalendarClock className="h-4 w-4 shrink-0 text-slate-400" /><div><div className="text-slate-400">Target date</div>{data.closed_at ? `Closed ${fmtDate(data.closed_at, false)}` : data.sla_due_at ? `${fmtDate(data.sla_due_at, false)} (${dueLabel(data.sla_due_at).text})` : '—'}</div></div>
              </div>
              {data.ai_summary && (
                <div className="mt-5 flex gap-2 rounded-lg border border-slate-100 bg-slate-50 p-3 text-sm text-slate-600">
                  <Bot className="h-4 w-4 shrink-0 text-violet-500" /><span>{data.ai_summary}</span>
                </div>
              )}
            </div>

            <div className="grid gap-5 md:grid-cols-2">
              <div className="card p-5">
                <h3 className="font-semibold">Updates</h3>
                <ol className="mt-4 space-y-4 border-l-2 border-blue-100 pl-4">
                  {[...data.timeline].reverse().map((t, i) => (
                    <li key={i} className="relative">
                      <span className="absolute -left-[23px] top-1 h-3 w-3 rounded-full border-2 border-white bg-blue-600" />
                      <div className="text-sm font-medium text-slate-800">{t.title}</div>
                      <div className="text-sm text-slate-600">{t.message}</div>
                      <div className="text-xs text-slate-400">{fmtDate(t.created_at)}</div>
                    </li>
                  ))}
                </ol>
              </div>
              <div className="space-y-5">
                {data.tasks.length > 0 && (
                  <div className="card p-5">
                    <h3 className="font-semibold">Work progress</h3>
                    <ul className="mt-3 divide-y divide-slate-100">
                      {data.tasks.map((t, i) => (
                        <li key={i} className="flex items-center justify-between gap-3 py-2 text-sm">
                          <div><div className="text-slate-800">{t.title}</div><div className="text-xs text-slate-500">{t.department}</div></div>
                          <StatusBadge status={t.status} />
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {data.latitude !== null && <LocationMap lat={data.latitude} lng={data.longitude} height={200} />}
                {data.evidence.length > 0 && (
                  <div className="grid grid-cols-3 gap-2">
                    {data.evidence.map((e) => (
                      <a key={e.id} href={e.url} target="_blank" rel="noreferrer" className="relative block aspect-square overflow-hidden rounded-lg border border-slate-200">
                        <img src={e.url} alt="" className="h-full w-full object-cover" />
                        {e.kind === 'completion_photo' && <span className="absolute bottom-1 left-1 rounded bg-emerald-600 px-1.5 text-[10px] text-white">After</span>}
                      </a>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </>
        )}
      </div>
    </PublicShell>
  )
}
