import {
  AlertTriangle, ArrowLeft, Bot, Building2, CheckCircle2, ClipboardList, Copy, Eye, FileText, GitMerge, History, Loader2,
  MapPin, RefreshCw, ShieldCheck, Sparkles, XCircle,
} from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { Link, useParams } from 'react-router-dom'
import { LocationMap } from '../../components/MapView'
import {
  Badge, CategoryBadge, ErrorBox, KeyValue, Modal, ModeBadge, PageHeader, PriorityBadge, Section, Spinner, StatusBadge,
} from '../../components/ui'
import AssignModal from './AssignModal'
import TaskRow from './TaskRow'
import { api, errorMessage } from '../../lib/api'
import { CATEGORY_LABELS, ROUTING_LABELS, dueLabel, fmtDate, humanize, inr, timeAgo } from '../../lib/format'
import type { AgentRun, ComplaintDetail as Detail } from '../../lib/types'
import { useApi } from '../../lib/useApi'

const AGENT_LABELS: Record<string, string> = {
  intake: 'Complaint Intake', text_analysis: 'Complaint Analysis', vision: 'Evidence (Photo) Analysis', routing: 'Location & Jurisdiction',
  classification: 'Classification & Priority', duplicates: 'Duplicate Detection', department: 'Department Identification',
  history: 'Historical Retrieval (RAG)', evaluation: 'Evaluation', planning: 'Resolution Planning', report: 'Report Compiler', sla: 'SLA Monitoring',
}

export default function ComplaintDetail() {
  const { id } = useParams()
  const { data: c, error, loading, reload, setData } = useApi(() => api.get<Detail>(`/api/complaints/${id}`), [id])
  const [modal, setModal] = useState<null | 'assign' | 'reject' | 'duplicate' | 'closure' | 'edit'>(null)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const [selectedRun, setSelectedRun] = useState<AgentRun | null>(null)

  // Poll while agents are running.
  useEffect(() => {
    if (!c || !['pending', 'processing'].includes(c.ai_status)) return
    const t = setTimeout(() => reload(true), 2500)
    return () => clearTimeout(t)
  }, [c]) // eslint-disable-line react-hooks/exhaustive-deps

  if (loading) return <Spinner />
  if (error || !c) return <ErrorBox message={error ?? 'Not found'} onRetry={() => reload()} />

  const act = async (fn: () => Promise<Detail | unknown>, close = true) => {
    setBusy(true); setActionError(null)
    try {
      const res = await fn()
      if (res && typeof res === 'object' && 'tracking_code' in res) setData(res as Detail)
      else await reload(true)
      if (close) setModal(null)
    } catch (e) {
      setActionError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }

  const report = c.case?.report ?? {}
  const vision = report.vision ?? {}
  const evaluation = report.evaluation ?? {}
  const dup = report.duplicates ?? {}
  const hist = report.history ?? {}
  const routing = report.routing ?? {}
  const textA = report.text_analysis ?? {}
  const intake = report.intake ?? {}
  const pendingClosure = c.approvals.find((a) => a.approval_type === 'closure' && a.decision === 'pending')
  const open = !['closed', 'rejected', 'duplicate'].includes(c.status)
  const due = dueLabel(c.sla_due_at, !open)
  const photos = c.evidence.filter((e) => e.kind === 'photo')
  const after = c.evidence.filter((e) => e.kind === 'completion_photo')
  const docs = c.evidence.filter((e) => e.kind === 'document')

  return (
    <div className="space-y-6">
      <Link to="/app/complaints" className="inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="h-4 w-4" /> Complaints</Link>
      <PageHeader
        title={c.title || 'Complaint'}
        subtitle={<span className="flex flex-wrap items-center gap-2">
          <span className="font-mono">{c.tracking_code}</span> · filed {fmtDate(c.created_at)} · {c.jurisdiction?.name ?? 'No jurisdiction'}
          <button className="text-slate-400 hover:text-slate-600" title="Copy code" onClick={() => navigator.clipboard?.writeText(c.tracking_code)}><Copy className="h-3.5 w-3.5" /></button>
        </span>}
        actions={(c.can_manage || c.can_assign) && open ? (
          <>
            {c.can_manage && pendingClosure && <button className="btn-success" onClick={() => setModal('closure')}><ShieldCheck className="h-4 w-4" /> Review closure</button>}
            {c.can_assign && ['under_review', 'assigned', 'in_progress', 'submitted', 'analyzing'].includes(c.status) && (
              <button className="btn-primary" onClick={() => setModal('assign')}><ClipboardList className="h-4 w-4" /> {c.tasks.length ? 'Add tasks' : c.can_manage ? 'Assign to departments' : 'Plan tasks'}</button>
            )}
            {c.can_manage && <>
              <button className="btn-secondary" onClick={() => setModal('edit')}>Edit</button>
              <button className="btn-secondary" onClick={() => setModal('duplicate')}><GitMerge className="h-4 w-4" /> Duplicate</button>
              <button className="btn-secondary text-red-600" onClick={() => setModal('reject')}><XCircle className="h-4 w-4" /> Reject</button>
            </>}
          </>
        ) : undefined}
      />

      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge status={c.status} /><CategoryBadge category={c.category} /><PriorityBadge priority={c.priority} />
        {c.department && <Badge className="bg-white text-slate-700 ring-slate-200"><Building2 className="h-3 w-3" />{c.department.name} <span className="font-mono">({c.department.code})</span></Badge>}
        {c.office && <Badge className="bg-white text-slate-700 ring-slate-200"><MapPin className="h-3 w-3" />{c.office.name}</Badge>}
        {c.routing_status === 'manual_review' && <Badge className="bg-amber-50 text-amber-800 ring-amber-200">{ROUTING_LABELS.manual_review}</Badge>}
        {c.routing_status === 'admin' && <Badge className="bg-slate-50 text-slate-600 ring-slate-200">{ROUTING_LABELS.admin}</Badge>}
        {open && c.sla_due_at && <Badge className={due.overdue ? 'bg-red-50 text-red-700 ring-red-200' : 'bg-white text-slate-600 ring-slate-200'}>{due.text}</Badge>}
        {c.duplicate_count > 0 && <Badge className="bg-blue-50 text-blue-700 ring-blue-200">+{c.duplicate_count} linked reports</Badge>}
      </div>
      {actionError && !modal && <ErrorBox message={actionError} />}

      {c.ai_status === 'processing' || c.ai_status === 'pending' ? (
        <div className="flex items-center gap-2 rounded-lg border border-violet-200 bg-violet-50 p-4 text-sm text-violet-700"><Loader2 className="h-4 w-4 animate-spin" /> AI agents are investigating this complaint…</div>
      ) : c.ai_status === 'failed' ? (
        <ErrorBox message={`AI analysis failed: ${c.ai_error}. Review manually or re-run.`} />
      ) : null}

      {dup.is_likely_duplicate && c.status !== 'duplicate' && (
        <div className="flex flex-wrap items-center gap-3 rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800">
          <AlertTriangle className="h-5 w-5" />
          <span className="flex-1">The Duplicate Detection Agent thinks this is the same issue as <Link className="font-mono font-semibold underline" to={`/app/complaints/${dup.duplicate_of_id}`}>{dup.duplicate_of_code}</Link>.</span>
          {c.can_manage && open && <button className="btn-secondary py-1" disabled={busy} onClick={() => act(() => api.post(`/api/complaints/${c.id}/mark-duplicate`, { duplicate_of_id: dup.duplicate_of_id, notes: '' }))}>Merge into {dup.duplicate_of_code}</button>}
        </div>
      )}
      {c.duplicate_of && (
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm">Merged into <Link to={`/app/complaints/${c.duplicate_of.id}`} className="font-mono font-semibold text-blue-700 underline">{c.duplicate_of.tracking_code}</Link>.</div>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          {/* -------- AI investigation report -------- */}
          {c.case && (
            <Section title="AI investigation report" icon={<Sparkles className="h-4 w-4 text-violet-600" />}
              actions={<div className="flex items-center gap-2"><ModeBadge mode={c.case.mode} /><Badge className="bg-slate-100 text-slate-600 ring-slate-200">v{c.case.version}</Badge>
                {c.can_manage && <button className="text-slate-400 hover:text-blue-600" title="Re-run agents" disabled={busy}
                  onClick={() => act(() => api.post(`/api/complaints/${c.id}/reanalyze`), false)}><RefreshCw className="h-4 w-4" /></button>}</div>}>
              <div className="mb-4 rounded-lg border border-violet-100 bg-violet-50/50 p-3 text-xs text-violet-800">
                Recommendations only. Review status: <b>{humanize(c.case.review_status)}</b>{c.case.reviewed_by && ` by ${c.case.reviewed_by.full_name} (${fmtDate(c.case.reviewed_at)})`}.
              </div>
              <p className="text-sm leading-relaxed text-slate-700">{c.case.summary}</p>

              <div className="mt-5 grid gap-3 sm:grid-cols-4">
                <Metric label="AI category" value={CATEGORY_LABELS[c.case.ai_category ?? ''] ?? '—'} sub={`${Math.round((c.case.confidence ?? 0) * 100)}% confidence`} />
                <Metric label="AI priority" value={(c.case.ai_priority ?? '—').toUpperCase()} />
                <Metric label="Severity" value={`${c.case.severity_score}/100`} bar={c.case.severity_score} />
                <Metric label="Est. cost" value={evaluation.estimated_cost_inr_max ? `${inr(evaluation.estimated_cost_inr_min)}–${inr(evaluation.estimated_cost_inr_max)}` : '—'} sub={evaluation.estimated_effort_hours ? `~${evaluation.estimated_effort_hours} h effort` : undefined} />
              </div>

              <div className="mt-6 grid gap-6 md:grid-cols-2">
                <ReportBlock icon={<Eye className="h-4 w-4" />} title="Photo analysis">
                  {vision.available ? (
                    <>
                      <p>{vision.scene_description}</p>
                      <p className="mt-1"><b>Detected:</b> {vision.detected_issue} ({vision.severity} severity)</p>
                      {vision.hazards?.length > 0 && <p className="mt-1"><b>Hazards:</b> {vision.hazards.join(', ')}</p>}
                      {vision.is_civic_issue === false && <p className="mt-1 font-medium text-red-600">Photo may not show a civic issue.</p>}
                    </>
                  ) : <p className="text-slate-500">{vision.reason ?? 'Not available'}</p>}
                </ReportBlock>
                <ReportBlock icon={<FileText className="h-4 w-4" />} title="Complaint analysis">
                  <p>{textA.summary}</p>
                  {textA.urgency_signals?.length > 0 && <p className="mt-1"><b>Urgency signals:</b> {textA.urgency_signals.join(', ')}</p>}
                  {textA.key_details?.length > 0 && <ul className="mt-1 list-disc pl-5">{textA.key_details.map((d: string) => <li key={d}>{d}</li>)}</ul>}
                </ReportBlock>
                <ReportBlock icon={<MapPin className="h-4 w-4" />} title="Location & routing">
                  <p>{routing.jurisdiction_name ? <>Routed to <b>{routing.jurisdiction_name}</b> ({humanize(routing.method ?? '')}{routing.distance_km != null ? `, ${routing.distance_km} km from centre` : ''})</> : routing.note}</p>
                  {c.location_info && Object.keys(c.location_info).length > 0 && (
                    <p className="mt-1"><b>Location:</b> {['ward', 'village', 'municipality', 'mandal', 'district'].filter((k) => c.location_info?.[k]).map((k) => `${humanize(k)} ${c.location_info![k]}`).join(' · ')}</p>
                  )}
                  {c.office && <p className="mt-1"><b>Responsible office:</b> {c.office.name} (complaint is inside its official service area)</p>}
                  <p className="mt-1">{report.department?.rationale}</p>
                  {report.department?.supporting_departments?.length > 0 && <p className="mt-1"><b>Supporting:</b> {report.department.supporting_departments.map((d: { code: string }) => d.code).join(', ')}</p>}
                  {intake.issues?.length > 0 && <ul className="mt-1 list-disc pl-5 text-amber-700">{intake.issues.map((i: string) => <li key={i}>{i}</li>)}</ul>}
                </ReportBlock>
                <ReportBlock icon={<AlertTriangle className="h-4 w-4" />} title="Evaluation">
                  <p>Safety risk: <b>{evaluation.safety_risk}</b> · Health risk: <b>{evaluation.public_health_risk}</b> · ~{evaluation.estimated_people_affected} people affected</p>
                  {evaluation.risks?.length > 0 && <p className="mt-1"><b>Risks:</b> {evaluation.risks.join(', ')}</p>}
                  {evaluation.required_resources?.length > 0 && <p className="mt-1"><b>Resources:</b> {evaluation.required_resources.join(', ')}</p>}
                  {evaluation.rationale && <p className="mt-1 text-slate-500">{evaluation.rationale}</p>}
                </ReportBlock>
                <ReportBlock icon={<GitMerge className="h-4 w-4" />} title="Duplicate check">
                  {dup.candidates?.length ? (
                    <ul className="space-y-1">
                      {dup.candidates.slice(0, 4).map((x: { complaint_id: number; tracking_code: string; distance_m: number | null; score: number; llm_reason?: string }) => (
                        <li key={x.complaint_id} className="flex justify-between gap-2">
                          <Link className="font-mono text-blue-700 hover:underline" to={`/app/complaints/${x.complaint_id}`}>{x.tracking_code}</Link>
                          <span className="text-slate-500">{x.distance_m != null ? `${x.distance_m} m · ` : ''}match {Math.round(x.score * 100)}%</span>
                        </li>
                      ))}
                    </ul>
                  ) : <p className="text-slate-500">No similar open complaints nearby.</p>}
                </ReportBlock>
                <ReportBlock icon={<History className="h-4 w-4" />} title="Area history (RAG)">
                  {(hist.insights ?? []).map((i: string) => <p key={i} className="mb-1">{i}</p>)}
                  {hist.recurring_issue && <p className="font-medium text-orange-700">Recurring issue in this area.</p>}
                  {hist.recommendation && <p className="mt-1 text-slate-600">{hist.recommendation}</p>}
                  {hist.similar_cases?.length > 0 && <p className="mt-1 text-xs text-slate-500">Similar past: {hist.similar_cases.slice(0, 3).map((s: { tracking_code: string }) => s.tracking_code).join(', ')}</p>}
                </ReportBlock>
              </div>

              {c.case.recommended_tasks.length > 0 && (
                <div className="mt-6">
                  <h3 className="mb-2 text-sm font-semibold text-slate-700">Recommended resolution plan</h3>
                  {report.planning?.resolution_summary && <p className="mb-2 text-sm text-slate-600">{report.planning.resolution_summary}</p>}
                  <ol className="space-y-2">
                    {c.case.recommended_tasks.map((t, i) => (
                      <li key={i} className="flex gap-3 rounded-lg border border-slate-100 p-3 text-sm">
                        <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-violet-100 text-xs font-semibold text-violet-700">{i + 1}</span>
                        <div className="flex-1">
                          <div className="font-medium text-slate-800">{t.title}</div>
                          <div className="text-xs text-slate-500">{t.department_name ?? CATEGORY_LABELS[t.department_category]} <span className="font-mono">{t.department_code}</span> · ~{t.estimated_hours} h
                            {t.depends_on.length > 0 && ` · after step ${t.depends_on.map((d) => d + 1).join(', ')}`}</div>
                        </div>
                      </li>
                    ))}
                  </ol>
                  {report.planning?.preventive_measures?.length > 0 && <p className="mt-2 text-xs text-slate-500"><b>Preventive:</b> {report.planning.preventive_measures.join(' · ')}</p>}
                </div>
              )}
            </Section>
          )}

          {/* -------- Official tasks -------- */}
          <Section title="Department tasks (official)" icon={<ClipboardList className="h-4 w-4 text-blue-600" />}>
            {c.tasks.length ? (
              <div className="space-y-3">{c.tasks.map((t) => <TaskRow key={t.id} task={t} allTasks={c.tasks} onChanged={() => reload(true)} />)}</div>
            ) : <p className="text-sm text-slate-500">No tasks assigned yet.{c.can_assign && open && ` Use “${c.can_manage ? 'Assign to departments' : 'Plan tasks'}” to create tasks from the AI plan.`}</p>}
          </Section>

          {/* -------- Agent timeline -------- */}
          <Section title="Agent activity" icon={<Bot className="h-4 w-4 text-violet-600" />}
            actions={<span className="text-xs text-slate-500">{c.agent_run_history} run(s)</span>}>
            {c.agent_runs.length ? (
              <ol className="relative space-y-2 border-l-2 border-violet-100 pl-5">
                {c.agent_runs.map((r) => (
                  <li key={r.id} className="relative">
                    <span className={`absolute -left-[27px] top-2 h-3 w-3 rounded-full border-2 border-white ${r.status === 'success' ? 'bg-violet-500' : 'bg-red-500'}`} />
                    <button className="flex w-full items-center justify-between gap-3 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-slate-50" onClick={() => setSelectedRun(r)}>
                      <span className="font-medium text-slate-700">{AGENT_LABELS[r.agent_name] ?? r.agent_name}</span>
                      <span className="flex items-center gap-2 text-xs text-slate-500"><ModeBadge mode={r.mode} />{r.duration_ms} ms</span>
                    </button>
                  </li>
                ))}
              </ol>
            ) : <p className="text-sm text-slate-500">No agent runs yet.</p>}
          </Section>
        </div>

        <div className="space-y-6">
          <Section title="Evidence">
            <div className="grid grid-cols-2 gap-2">
              {photos.map((e) => <a key={e.id} href={e.url} target="_blank" rel="noreferrer"><img src={e.url} alt="Complaint" className="aspect-square w-full rounded-lg border border-slate-200 object-cover" /></a>)}
            </div>
            {after.length > 0 && (<><div className="mb-1 mt-3 text-xs font-semibold uppercase text-emerald-700">After (completion)</div>
              <div className="grid grid-cols-2 gap-2">{after.map((e) => <a key={e.id} href={e.url} target="_blank" rel="noreferrer"><img src={e.url} alt="Completion" className="aspect-square w-full rounded-lg border border-emerald-200 object-cover" /></a>)}</div></>)}
            {docs.map((d) => <a key={d.id} href={d.url} target="_blank" rel="noreferrer" className="mt-2 flex items-center gap-2 text-sm text-blue-700 hover:underline"><FileText className="h-4 w-4" />{d.filename}</a>)}
            {c.description && <p className="mt-4 whitespace-pre-line text-sm text-slate-700">“{c.description}”</p>}
          </Section>
          <Section title="Location">
            {c.latitude !== null ? <LocationMap lat={c.latitude} lng={c.longitude} accuracy={c.location_accuracy_m} height={220} /> : <p className="text-sm text-slate-500">No coordinates.</p>}
            <div className="mt-3 text-sm text-slate-600">
              {c.landmark && <div><b>Landmark:</b> {c.landmark}</div>}
              {c.address && <div>{c.address}</div>}
              <div className="text-xs text-slate-400">Source: {humanize(c.location_source)}{c.latitude !== null && ` · ${c.latitude.toFixed(5)}, ${c.longitude?.toFixed(5)}`}</div>
            </div>
          </Section>
          <Section title="Citizen">
            <KeyValue items={[['Name', c.citizen_name], ['Mobile', c.citizen_phone], ['Email', c.citizen_email || '—'], ['Chosen category', CATEGORY_LABELS[c.citizen_category ?? ''] ?? 'Not chosen']]} />
          </Section>
          {c.approvals.length > 0 && (
            <Section title="Approvals">
              <ul className="space-y-3 text-sm">
                {c.approvals.map((a) => (
                  <li key={a.id} className="rounded-lg border border-slate-100 p-3">
                    <div className="flex items-center justify-between"><span className="font-medium">{humanize(a.approval_type)}</span><StatusBadge status={a.decision === 'approved' ? 'completed' : a.decision === 'rejected' ? 'rejected' : 'pending'} /></div>
                    {a.request_notes && <p className="mt-1 text-slate-600">{a.request_notes}</p>}
                    {a.decided_by && <p className="mt-1 text-xs text-slate-500">{a.decision} by {a.decided_by.full_name} · {fmtDate(a.decided_at)}{a.decision_notes && ` — ${a.decision_notes}`}</p>}
                  </li>
                ))}
              </ul>
            </Section>
          )}
          {c.sla.length > 0 && (
            <Section title="SLA">
              <ul className="space-y-2 text-sm">
                {c.sla.map((s) => (
                  <li key={s.id} className="flex items-start justify-between gap-2">
                    <div>
                      <div className="text-slate-700">{s.task_id ? c.tasks.find((t) => t.id === s.task_id)?.title ?? `Task #${s.task_id}` : 'Complaint resolution'}</div>
                      <div className="text-xs text-slate-500">{s.sla_hours} h · due {fmtDate(s.due_at)}</div>
                      {s.recommendation && s.status !== 'met' && <div className="mt-0.5 text-xs text-amber-700">{s.recommendation}</div>}
                    </div>
                    <StatusBadge status={s.status} />
                  </li>
                ))}
              </ul>
            </Section>
          )}
          <Section title="Citizen updates">
            <ol className="space-y-3 text-sm">
              {[...c.timeline].reverse().map((t, i) => (
                <li key={i}><div className="font-medium text-slate-700">{t.title}</div><div className="text-slate-500">{t.message}</div><div className="text-xs text-slate-400">{timeAgo(t.created_at)}</div></li>
              ))}
            </ol>
          </Section>
        </div>
      </div>

      {modal === 'assign' && <AssignModal complaint={c} onClose={() => setModal(null)} onSaved={(d) => { setData(d); setModal(null) }} />}
      {modal === 'reject' && <ReasonModal title="Reject complaint" label="Reason (shown to the citizen)" confirm="Reject" danger busy={busy} error={actionError}
        onClose={() => setModal(null)} onSubmit={(reason) => act(() => api.post(`/api/complaints/${c.id}/reject`, { reason }))} />}
      {modal === 'duplicate' && <DuplicateModal busy={busy} error={actionError} defaultId={dup.duplicate_of_id} onClose={() => setModal(null)}
        onSubmit={(dupId, notes) => act(() => api.post(`/api/complaints/${c.id}/mark-duplicate`, { duplicate_of_id: dupId, notes }))} />}
      {modal === 'closure' && <ClosureModal busy={busy} error={actionError} onClose={() => setModal(null)}
        onSubmit={(decision, notes) => act(() => api.post(`/api/complaints/${c.id}/closure/decision`, { decision, notes }))} />}
      {modal === 'edit' && <EditModal complaint={c} busy={busy} error={actionError} onClose={() => setModal(null)}
        onSubmit={(body) => act(() => api.patch(`/api/complaints/${c.id}`, body))} />}
      {selectedRun && (
        <Modal title={`${AGENT_LABELS[selectedRun.agent_name] ?? selectedRun.agent_name} — output`} onClose={() => setSelectedRun(null)} wide>
          <div className="mb-3 flex flex-wrap gap-2 text-xs"><ModeBadge mode={selectedRun.mode} />{selectedRun.model && <Badge className="bg-slate-100 ring-slate-200">{selectedRun.model}</Badge>}<Badge className="bg-slate-100 ring-slate-200">{selectedRun.duration_ms} ms</Badge><StatusBadge status={selectedRun.status === 'success' ? 'completed' : 'rejected'} /></div>
          {selectedRun.error && <ErrorBox message={selectedRun.error} />}
          <div className="text-xs font-semibold uppercase text-slate-400">Input</div>
          <pre className="mt-1 max-h-40 overflow-auto rounded-lg bg-slate-50 p-3 text-xs">{JSON.stringify(selectedRun.input_summary, null, 2)}</pre>
          <div className="mt-3 text-xs font-semibold uppercase text-slate-400">Structured output</div>
          <pre className="mt-1 max-h-96 overflow-auto rounded-lg bg-slate-900 p-3 text-xs text-slate-100">{JSON.stringify(selectedRun.output, null, 2)}</pre>
        </Modal>
      )}
    </div>
  )
}

function Metric({ label, value, sub, bar }: { label: string; value: string; sub?: string; bar?: number }) {
  return (
    <div className="rounded-lg border border-slate-100 bg-slate-50 p-3">
      <div className="text-xs text-slate-500">{label}</div>
      <div className="mt-0.5 font-semibold text-slate-900">{value}</div>
      {bar !== undefined && <div className="mt-1.5 h-1.5 rounded-full bg-slate-200"><div className={`h-1.5 rounded-full ${bar >= 80 ? 'bg-red-500' : bar >= 60 ? 'bg-orange-500' : bar >= 40 ? 'bg-yellow-500' : 'bg-emerald-500'}`} style={{ width: `${bar}%` }} /></div>}
      {sub && <div className="text-xs text-slate-400">{sub}</div>}
    </div>
  )
}

function ReportBlock({ icon, title, children }: { icon: ReactNode; title: string; children: ReactNode }) {
  return (
    <div>
      <h3 className="mb-1.5 flex items-center gap-1.5 text-sm font-semibold text-slate-700"><span className="text-violet-500">{icon}</span>{title}</h3>
      <div className="text-sm text-slate-600">{children}</div>
    </div>
  )
}

function ReasonModal({ title, label, confirm, danger, busy, error, onClose, onSubmit }: {
  title: string; label: string; confirm: string; danger?: boolean; busy: boolean; error: string | null; onClose: () => void; onSubmit: (v: string) => void
}) {
  const [v, setV] = useState('')
  return (
    <Modal title={title} onClose={onClose}>
      <label className="label">{label}</label>
      <textarea className="input min-h-24" value={v} onChange={(e) => setV(e.target.value)} />
      {error && <div className="mt-3"><ErrorBox message={error} /></div>}
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn-secondary" onClick={onClose}>Cancel</button>
        <button className={danger ? 'btn-danger' : 'btn-primary'} disabled={busy || v.trim().length < 5} onClick={() => onSubmit(v.trim())}>{busy && <Loader2 className="h-4 w-4 animate-spin" />}{confirm}</button>
      </div>
    </Modal>
  )
}

function DuplicateModal({ busy, error, defaultId, onClose, onSubmit }: { busy: boolean; error: string | null; defaultId?: number; onClose: () => void; onSubmit: (id: number, notes: string) => void }) {
  const [code, setCode] = useState(defaultId ? String(defaultId) : '')
  const [notes, setNotes] = useState('')
  const [lookupError, setLookupError] = useState<string | null>(null)
  const submit = async () => {
    setLookupError(null)
    let id = Number(code)
    if (!id) {
      try {
        const r = await api.get<{ items: { id: number }[] }>('/api/complaints', { q: code.trim(), page_size: 1 })
        id = r.items[0]?.id
      } catch { /* handled below */ }
    }
    if (!id) return setLookupError('Complaint not found. Enter its tracking code or ID.')
    onSubmit(id, notes)
  }
  return (
    <Modal title="Mark as duplicate" onClose={onClose}>
      <label className="label">Original complaint (tracking code or ID)</label>
      <input className="input font-mono" value={code} onChange={(e) => setCode(e.target.value)} placeholder="GRV-XXXXXXXX" />
      <label className="label mt-3">Note for the citizen (optional)</label>
      <input className="input" value={notes} onChange={(e) => setNotes(e.target.value)} />
      {(lookupError || error) && <div className="mt-3"><ErrorBox message={lookupError ?? error ?? ''} /></div>}
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn-secondary" onClick={onClose}>Cancel</button>
        <button className="btn-primary" disabled={busy || !code.trim()} onClick={submit}>{busy && <Loader2 className="h-4 w-4 animate-spin" />}Merge</button>
      </div>
    </Modal>
  )
}

function ClosureModal({ busy, error, onClose, onSubmit }: { busy: boolean; error: string | null; onClose: () => void; onSubmit: (d: 'approved' | 'rejected', notes: string) => void }) {
  const [notes, setNotes] = useState('')
  return (
    <Modal title="Verify work and decide closure" onClose={onClose}>
      <p className="text-sm text-slate-600">All department tasks are reported complete. Check the completion notes and photos, then approve closure or send it back.</p>
      <label className="label mt-3">Notes</label>
      <textarea className="input min-h-20" value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="e.g. Verified on site" />
      {error && <div className="mt-3"><ErrorBox message={error} /></div>}
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn-secondary text-red-600" disabled={busy} onClick={() => onSubmit('rejected', notes)}><XCircle className="h-4 w-4" /> Reject &amp; reopen</button>
        <button className="btn-success" disabled={busy} onClick={() => onSubmit('approved', notes)}><CheckCircle2 className="h-4 w-4" /> Approve closure</button>
      </div>
    </Modal>
  )
}

function EditModal({ complaint, busy, error, onClose, onSubmit }: { complaint: Detail; busy: boolean; error: string | null; onClose: () => void; onSubmit: (b: object) => void }) {
  const [category, setCategory] = useState(complaint.category ?? '')
  const [priority, setPriority] = useState(complaint.priority)
  const [departmentId, setDepartmentId] = useState(complaint.department?.id ?? 0)
  const depts = useApi(() => api.get<{ id: number; name: string; code: string }[]>('/api/departments', { jurisdiction_id: complaint.jurisdiction?.id }), [])
  return (
    <Modal title="Edit classification (official override)" onClose={onClose}>
      <div className="space-y-3">
        <div><label className="label">Category</label>
          <select className="input" value={category} onChange={(e) => setCategory(e.target.value)}>
            {Object.entries(CATEGORY_LABELS).filter(([k]) => k !== 'unclassified').map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select></div>
        <div><label className="label">Priority (changes the SLA deadline)</label>
          <select className="input" value={priority} onChange={(e) => setPriority(e.target.value as typeof priority)}>
            {['critical', 'high', 'medium', 'low'].map((p) => <option key={p} value={p}>{p}</option>)}
          </select></div>
        <div><label className="label">Responsible department</label>
          <select className="input" value={departmentId} onChange={(e) => setDepartmentId(Number(e.target.value))}>
            <option value={0}>—</option>
            {depts.data?.map((d) => <option key={d.id} value={d.id}>{d.name} ({d.code})</option>)}
          </select></div>
      </div>
      {error && <div className="mt-3"><ErrorBox message={error} /></div>}
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn-secondary" onClick={onClose}>Cancel</button>
        <button className="btn-primary" disabled={busy} onClick={() => onSubmit({ category, priority, ...(departmentId ? { department_id: departmentId } : {}) })}>Save</button>
      </div>
    </Modal>
  )
}
