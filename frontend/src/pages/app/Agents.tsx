import {
  AlarmClock, ArrowDown, Bot, Building2, Eye, FileSearch, FileText, GitMerge, History, Inbox, ListChecks, MapPin, Scale, Tags, Workflow,
} from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Badge, ErrorBox, Modal, ModeBadge, PageHeader, Spinner, StatusBadge } from '../../components/ui'
import { api } from '../../lib/api'
import { timeAgo } from '../../lib/format'
import type { AgentRun } from '../../lib/types'
import { useApi } from '../../lib/useApi'

interface AgentInfo {
  key: string; name: string; description: string; uses_llm: boolean; runs: number; success: number; failed: number; llm_runs: number
  avg_ms: number | null; success_rate: number | null; last_run_at: string | null
}
interface Catalog { agents: AgentInfo[]; config: Record<string, string | boolean | null> }

const ICONS: Record<string, ReactNode> = {
  intake: <Inbox className="h-5 w-5" />, text_analysis: <FileText className="h-5 w-5" />, vision: <Eye className="h-5 w-5" />,
  routing: <MapPin className="h-5 w-5" />, classification: <Tags className="h-5 w-5" />, duplicates: <GitMerge className="h-5 w-5" />,
  department: <Building2 className="h-5 w-5" />, history: <History className="h-5 w-5" />, evaluation: <Scale className="h-5 w-5" />,
  planning: <ListChecks className="h-5 w-5" />, report: <Workflow className="h-5 w-5" />, sla: <AlarmClock className="h-5 w-5" />,
}
const FLOW: string[][] = [['intake'], ['text_analysis', 'vision', 'routing'], ['classification'], ['duplicates', 'department', 'history'], ['evaluation'], ['planning'], ['report']]

export default function Agents() {
  const catalog = useApi(() => api.get<Catalog>('/api/agents'))
  const [agent, setAgent] = useState<AgentInfo | null>(null)
  if (catalog.loading) return <Spinner />
  if (catalog.error || !catalog.data) return <ErrorBox message={catalog.error ?? 'No data'} onRetry={() => catalog.reload()} />
  const { agents, config } = catalog.data
  const byKey = Object.fromEntries(agents.map((a) => [a.key, a]))

  return (
    <div className="space-y-6">
      <PageHeader title="AI agents" subtitle="Specialised agents coordinated by a central LangGraph orchestrator. Their output is advice; officials make the decisions." />

      <div className="card grid gap-4 p-5 text-sm sm:grid-cols-2 lg:grid-cols-4">
        <Cfg label="Orchestrator" value={String(config.orchestrator)} />
        <Cfg label="Language model" value={config.llm_enabled ? String(config.llm_model) : 'Not configured: rule-based mode'} ok={Boolean(config.llm_enabled)} />
        <Cfg label="Vision model (photos)" value={config.vision_enabled ? String(config.vision_model) : 'Not configured'} ok={Boolean(config.vision_enabled)} />
        <Cfg label="Model endpoint" value={String(config.llm_endpoint ?? '—')} />
        <Cfg label="Vector store / embeddings" value={`${config.vector_store} · ${config.embeddings}`} />
        <Cfg label="Database" value={String(config.database)} />
        <Cfg label="Evidence storage" value={String(config.storage)} />
      </div>

      <div className="card p-5">
        <h2 className="mb-4 font-semibold">Investigation workflow</h2>
        <div className="flex flex-col items-center gap-2">
          {FLOW.map((stage, i) => (
            <div key={i} className="flex w-full flex-col items-center gap-2">
              <div className="flex w-full flex-wrap justify-center gap-2">
                {stage.map((k) => (
                  <button key={k} onClick={() => setAgent(byKey[k])}
                    className="flex min-w-44 items-center gap-2 rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-left text-sm text-blue-900 hover:bg-blue-100">
                    <span className="text-blue-600">{ICONS[k]}</span>{byKey[k]?.name}
                  </button>
                ))}
              </div>
              {i < FLOW.length - 1 && <ArrowDown className="h-4 w-4 text-slate-300" />}
            </div>
          ))}
          <p className="mt-2 text-xs text-slate-500">Agents on the same row run in parallel. The SLA Monitoring Agent runs separately on a schedule.</p>
        </div>
      </div>

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {agents.map((a) => (
          <button key={a.key} onClick={() => setAgent(a)} className="card p-4 text-left transition hover:border-blue-300 hover:shadow">
            <div className="flex items-start gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-violet-50 text-violet-600">{ICONS[a.key] ?? <Bot className="h-5 w-5" />}</div>
              <div className="min-w-0">
                <div className="font-medium text-slate-900">{a.name}</div>
                <div className="mt-0.5 flex flex-wrap gap-1">
                  {a.uses_llm ? <Badge className="bg-violet-50 text-violet-700 ring-violet-200">Uses AI model</Badge> : <Badge className="bg-slate-100 text-slate-600 ring-slate-200">Deterministic</Badge>}
                </div>
              </div>
            </div>
            <p className="mt-3 text-sm text-slate-600">{a.description}</p>
            <div className="mt-4 grid grid-cols-3 gap-2 text-center text-xs">
              <div className="rounded bg-slate-50 py-1.5"><div className="font-semibold text-slate-900">{a.runs}</div>runs</div>
              <div className="rounded bg-slate-50 py-1.5"><div className="font-semibold text-slate-900">{a.success_rate ?? '—'}{a.success_rate !== null && '%'}</div>success</div>
              <div className="rounded bg-slate-50 py-1.5"><div className="font-semibold text-slate-900">{a.avg_ms ?? '—'}{a.avg_ms !== null && ' ms'}</div>avg time</div>
            </div>
            <div className="mt-2 text-xs text-slate-400">{a.last_run_at ? `Last run ${timeAgo(a.last_run_at)}` : 'Not run yet'}{a.uses_llm && a.runs > 0 && ` · ${a.llm_runs} with AI model`}</div>
          </button>
        ))}
      </div>
      {agent && <RunsModal agent={agent} onClose={() => setAgent(null)} />}
    </div>
  )
}

function Cfg({ label, value, ok }: { label: string; value: string; ok?: boolean }) {
  return (
    <div>
      <div className="text-xs uppercase tracking-wide text-slate-400">{label}</div>
      <div className={`mt-0.5 font-medium ${ok === false ? 'text-amber-700' : 'text-slate-800'}`}>{value}</div>
    </div>
  )
}

function RunsModal({ agent, onClose }: { agent: AgentInfo; onClose: () => void }) {
  const runs = useApi(() => api.get<AgentRun[]>('/api/agents/runs', { agent: agent.key, limit: 25 }), [agent.key])
  const [open, setOpen] = useState<number | null>(null)
  return (
    <Modal title={`${agent.name}: recent runs`} onClose={onClose} wide>
      <p className="mb-4 text-sm text-slate-600">{agent.description}</p>
      {runs.loading ? <Spinner /> : runs.error ? <ErrorBox message={runs.error} /> : !runs.data?.length ? <p className="text-sm text-slate-500">No runs yet.</p> : (
        <ul className="divide-y divide-slate-100">
          {runs.data.map((r) => (
            <li key={r.id} className="py-2">
              <button className="flex w-full items-center justify-between gap-2 text-left text-sm" onClick={() => setOpen(open === r.id ? null : r.id)}>
                <span className="flex items-center gap-2"><FileSearch className="h-4 w-4 text-slate-400" />
                  {r.tracking_code ? <Link to={`/app/complaints/${r.complaint_id}`} className="font-mono text-blue-700 hover:underline" onClick={(e) => e.stopPropagation()}>{r.tracking_code}</Link> : 'Scheduled run'}
                  <span className="text-xs text-slate-400">{timeAgo(r.created_at)}</span></span>
                <span className="flex items-center gap-2 text-xs"><ModeBadge mode={r.mode} /><StatusBadge status={r.status === 'success' ? 'completed' : 'rejected'} />{r.duration_ms} ms</span>
              </button>
              {open === r.id && <pre className="mt-2 max-h-72 overflow-auto rounded-lg bg-slate-900 p-3 text-xs text-slate-100">{JSON.stringify(r.output, null, 2)}</pre>}
            </li>
          ))}
        </ul>
      )}
    </Modal>
  )
}
