# AI-Powered Multi-Agent Citizen Grievance Investigation & Resolution System

A web application where citizens report civic problems with a **photo and their location**, with no login. A team of AI agents (LangGraph) then investigates each complaint and routes it to the right **local body** (Kakinada, Korangi, Samalkot, …) and **department** (Roads `KKD-RD`, Water `KKD-WS`, …). Officials review the AI report, assign tasks, track deadlines and approve closure.

```
frontend/   React 19 + TypeScript + Tailwind CSS 4 + Vite (web app)
backend/    Python FastAPI + SQLAlchemy + LangGraph agents + Chroma (RAG)
```

- Database: **Supabase Postgres**. An SQLite file is used automatically when no database URL is set.
- Evidence storage: **Cloudinary**, then **Supabase Storage**, then local disk, depending on which keys are set.
- AI: any **OpenAI-compatible endpoint serving open-source models** (Groq, OpenRouter, Ollama, vLLM).
- No Docker needed.

---

## 1. How it works

### Citizens (public, no login)
- **Report issue** (`/report`): add photos (camera or gallery), set the location (GPS, map pin, or the photo's EXIF GPS), and optionally choose a category and add a short description. Name and mobile are required; PDFs are optional.
  You get a tracking code like `GRV-7K2M9QXA`.
- **Track** (`/track`): enter the code and the last 4 digits of your mobile to see:
  - status and progress stages
  - department tasks and the updates timeline
  - after-work photos

### Officials (login, role-based)
| Role | Sees |
|---|---|
| `super_admin` | Every jurisdiction |
| `jurisdiction_lead` (e.g. Kakinada Commissioner) | All complaints of their local body, all its departments; assigns, rejects, merges, approves closure |
| `department_officer` (e.g. `KKD-RD` Roads) | Complaints and tasks of their department; updates task progress, uploads completion photos |

Pages:
- Dashboard: stats, 30-day trend, category/priority/status/department charts, complaint map
- Complaints table with filters
- Complaint detail: AI investigation report, agent activity log with each agent's structured output, official tasks, approvals, SLA, citizen timeline
- Department tasks
- SLA & overdue
- Departments
- AI agents: workflow diagram, per-agent stats and recent runs
- Notifications

### Complaint workflow
1. Citizen submits → stored in the database → **AI pipeline runs in the background**.
2. Agents analyse, classify, detect duplicates, route to jurisdiction and department, retrieve history, evaluate, and plan → **investigation report**.
3. Status becomes **Under review**; the jurisdiction lead and department officers are notified.
4. Lead reviews the report and **assigns tasks** (pre-filled from the AI plan, editable, with dependencies and due dates).
5. Officers start and complete tasks (notes and an after photo are required for completion). Dependent tasks stay locked until their prerequisites are done.
6. When all tasks are done → **closure request** → lead **approves** (closed) or **rejects** (tasks reopen).
7. The SLA agent watches deadlines every 15 minutes and escalates (levels 1–3).
8. The citizen sees each step on the tracking page.

> AI output is stored separately (`investigation_cases`, `agent_runs`) from official decisions (`department_tasks`, `approvals`). The AI only recommends; officials decide.

---

## 2. The AI agents (LangGraph)

```
intake ─┬─ text_analysis ─┐
        ├─ vision ────────┼─ classification ─┬─ duplicates ─┐
        └─ routing ───────┘                  ├─ department ─┼─ evaluation ─ planning ─ report
                                             └─ history ────┘
(sla runs separately on a schedule)
```

| Agent | What it does |
|---|---|
| Complaint Intake | Validates the submission (photo, GPS accuracy, description) and lists gaps |
| Complaint Analysis | Reads the citizen's text (English/Telugu): summary, issue type, urgency signals, key details |
| **Evidence (Photo) Analysis** | **Vision model** looks at the photo: what it shows (pothole, leaking pipe, garbage, fallen wire…), severity, hazards, whether it is a real civic issue |
| Location & Jurisdiction | Maps GPS to the local body (Kakinada / Korangi / …) by distance to each jurisdiction's boundary |
| Classification & Priority | Combines text and photo → category + priority (critical/high/medium/low) + confidence |
| Duplicate Detection | Finds open complaints nearby (geo radius + semantic similarity + category); the LLM confirms |
| Department Identification | Picks the responsible department code (e.g. `KKD-RD`) and supporting departments |
| Historical Retrieval (RAG) | Chroma vector search over past complaints, for this area and overall: recurring issues, how they were fixed |
| Evaluation | Severity score 0–100, safety/health risk, people affected, cost & effort estimate, resources |
| Resolution Planning | Step-by-step departmental tasks with dependencies (e.g. Water repair → Roads restoration) |
| Report Compiler (orchestrator) | Builds the investigation report, sets the SLA deadline, notifies officials and the citizen |
| SLA Monitoring | Finds at-risk and overdue complaints and tasks, recommends escalation |

Every agent run is logged in `agent_runs` with its input, structured JSON output, model, mode and duration. All LLM outputs are validated with Pydantic schemas.

If no model is configured, or a model call fails, each agent falls back to **rule-based mode** (keywords, geo math, templates). The system keeps working; the UI marks those results as "Rule-based".

### Recommended open-source models
| Use | Model | Where |
|---|---|---|
| Photo analysis (vision) | **Llama 4 Scout** `meta-llama/llama-4-scout-17b-16e-instruct` | Groq (fast, free tier) |
| Photo analysis (vision) | **Qwen2.5-VL** `qwen2.5vl:7b` (local) / `qwen/qwen2.5-vl-72b-instruct` | Ollama / OpenRouter |
| Text agents | **Llama 3.3 70B** `llama-3.3-70b-versatile` | Groq |
| Text agents (local) | `llama3.1:8b` or `qwen2.5:7b` | Ollama |

Qwen2.5-VL is very good at reading real-world street photos. Llama 4 Scout on Groq is the easiest start: one API key covers both text and vision.

---

## 3. Setup (Windows / macOS / Linux, no Docker)

Requirements: **Python 3.11+**, **Node.js 20+**, a **Supabase** project (free tier is fine).

### 3.1 Supabase
1. Create a project at https://supabase.com.
2. **Database URL:** Dashboard → **Connect** → copy the **Session pooler** connection string (port 5432) and put your DB password in it.
   Tables are created automatically on first start. RLS is enabled on every table, so they are not exposed through Supabase's public Data API; only the backend reads them.
3. *(Optional, for photo storage)* Storage → create a **public** bucket named `complaint-evidence`. Project Settings → API → copy the URL and the **service_role** key.
   Alternatively, use Cloudinary.

### 3.2 Backend
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # macOS/Linux: cp .env.example .env
```
Fill in `backend/.env` (every key is explained in the file):

| Key | Value |
|---|---|
| `DATABASE_URL` | Supabase connection string |
| `JWT_SECRET` | Long random string: `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `VISION_MODEL` | Your model endpoint (see the examples in the file) |
| `CLOUDINARY_*` **or** `SUPABASE_URL` + `SUPABASE_SERVICE_ROLE_KEY` | Photo storage (optional; local disk otherwise) |

Load sample data and start the API:
```powershell
python -m app.seed --reset        # 5 jurisdictions, 30 departments, officials, 22 sample complaints
python -m uvicorn app.main:app --reload --port 8000
```
- The seed runs the sample complaints through the agents in **rule-based mode** so it is fast and free. Add `--with-llm` to use your configured model.
- `--reset` **drops all tables** first: never run it against a database with real data.
- API docs: http://localhost:8000/docs · health check: http://localhost:8000/api/health

### 3.3 Frontend
```powershell
cd frontend
npm install
npm run dev
```
Open http://localhost:5173. In development, Vite proxies `/api` and `/uploads` to the backend on port 8000.
For a separately hosted API, set `VITE_API_URL` in `frontend/.env`.

Production build: `npm run build` → static files in `frontend/dist/`.

### 3.4 Sample logins (seed data, change them before any real use)
| Role | Email | Password |
|---|---|---|
| State admin | `admin@grievance.gov.in` | `Admin@123` |
| Kakinada lead | `lead.kakinada@grievance.gov.in` | `Password@123` |
| Korangi lead | `lead.korangi@grievance.gov.in` | `Password@123` |
| Kakinada Roads officer (`KKD-RD`) | `rd.kakinada@grievance.gov.in` | `Password@123` |
| Kakinada Water officer (`KKD-WS`) | `ws.kakinada@grievance.gov.in` | `Password@123` |

Other jurisdictions follow the same pattern: `lead.<name>@…` and `<dept>.<name>@…`.
- Names: kakinada, korangi, samalkot, peddapuram, pithapuram
- Department prefixes: rd, ws, el, sn, tp, ps

---

## 4. Jurisdictions & department codes

| Code | Local body | Departments |
|---|---|---|
| KKD | Kakinada Municipal Corporation | `KKD-RD` Roads & Buildings · `KKD-WS` Water Supply · `KKD-EL` Electricity · `KKD-SN` Sanitation · `KKD-TP` Town Planning (construction) · `KKD-PS` Public Services |
| KRG | Korangi | `KRG-RD` … `KRG-PS` |
| SMK | Samalkot | `SMK-…` |
| PDP | Peddapuram | `PDP-…` |
| PTP | Pithapuram | `PTP-…` |

Each jurisdiction has a centre point and radius, used to route complaints by GPS. To add or change one, edit `JURISDICTIONS` in `backend/app/seed.py`. Routing rules for a complaint outside every boundary:
- close to a boundary (within 2.5× its radius): goes to the nearest body, with lower confidence
- otherwise: matched by a place name in the description
- otherwise: goes to the state administrator

---

## 5. Database tables

`users`, `jurisdictions`, `departments`, `complaints`, `investigation_cases`, `evidence`, `agent_runs`, `department_tasks`, `task_dependencies`, `sla_records`, `approvals`, `notifications`. All have foreign keys; see `backend/app/models.py`.

## 6. Main API endpoints
| Method & path | Purpose |
|---|---|
| `POST /api/public/complaints` | Public complaint submission (multipart: photos, docs, lat/lng, details); rate-limited |
| `GET /api/public/complaints/{code}?phone=1234` | Public tracking |
| `POST /api/auth/login` · `GET /api/auth/me` | Officials' auth (JWT) |
| `GET /api/complaints` · `GET /api/complaints/{id}` · `GET /api/complaints/map` | Scoped by role |
| `POST /api/complaints/{id}/assign` · `/reject` · `/mark-duplicate` · `/reanalyze` · `/closure/decision` | Official actions |
| `GET /api/tasks` · `PATCH /api/tasks/{id}` · `POST /api/tasks/{id}/evidence` | Department work |
| `GET /api/dashboard/stats` · `GET /api/sla` · `POST /api/sla/run` · `GET /api/agents` · `GET /api/notifications` | Monitoring |

## 7. Project structure
```
backend/app/
  main.py            FastAPI app, CORS, error handlers, SLA background loop
  config.py          settings from .env
  database.py        engine (Supabase Postgres / SQLite fallback), RLS on Postgres
  models.py          SQLAlchemy tables
  security.py        bcrypt, JWT, role scoping
  ai/graph.py        LangGraph orchestrator
  ai/agents.py       the specialised agents + Pydantic output schemas
  ai/llm.py          OpenAI-compatible client (text + vision), JSON validation, retries
  ai/vectorstore.py  Chroma RAG store
  ai/heuristics.py   rule-based fallbacks
  routers/           public, auth, complaints, tasks, dashboard, org, agents/sla/notifications
  services/          storage (Cloudinary/Supabase/local), geo + EXIF, notifications, SLA
  seed.py            sample data
frontend/src/
  pages/public/      Landing, Report, Track
  pages/app/         Dashboard, Complaints, ComplaintDetail, Tasks, Overdue, Departments, Agents, Notifications
  components/        Layout, maps (Leaflet/OpenStreetMap), UI kit
  lib/               API client, auth, types, formatting
```

## 8. Notes & limits (prototype)
- Citizen notifications are shown on the tracking page. SMS/WhatsApp delivery is not wired up; add a provider in `services/notify.py`.
- The public rate limit is in-memory (per process). Use Redis or an API gateway when running several workers.
- Chroma data lives in `backend/data/chroma`. If it is lost, re-run analysis on complaints (the "re-run agents" button) to index them again. `python -m app.seed` refuses to run on a database that already has data; only `--reset` wipes and re-seeds.
- Map tiles come from OpenStreetMap. For heavy production traffic, use your own tile provider.
