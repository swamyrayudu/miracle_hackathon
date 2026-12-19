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
| `department_officer` (e.g. `KKD-EL` Electricity) | Complaints of their department, or only their office if they have one. Plans tasks for their own department and gives them to field staff; can ask for closure |
| `supervisor` | Same view as the department officer, read-only: monitors complaints, tasks and each team member's workload |
| `field_staff` | Only the tasks given to them (**My tasks**): starts, blocks and completes them, uploads completion photos, gets directions to the spot |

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

### Locations & Departments page (state administrator)

Sidebar → **Locations & Offices** (only the state administrator sees it). Four tabs:

- **Import from Excel:** upload the district workbook (.xlsx or .csv). Every sheet is read and the columns are recognised from their headings: District, Municipality, Mandal, Ward, Village, Department, Office, Address, Phone, Email, Latitude, Longitude. The preview shows missing information, wrong coordinates and duplicate rows. Correct cells in the table, press **Check again**, then **Save**. Imported offices start with routing switched **off**. Coordinates are never invented: offices without them are listed so you can place them on the map. A **Template** button downloads an example workbook.
- **Map & offices:** search a place, go to a local body, add an office by clicking its location, drag its pin, tick **Location verified**, draw (or upload GeoJSON/KML) its **service area**, then switch **Automatic routing** on. **Test routing** shows where a complaint from any spot would go, and why.
- **Departments & places:** add or edit departments (Electricity, Water Supply, Sanitation, Roads, Drainage, Other …), districts, municipalities, mandals, wards and villages, and their boundaries.
- **Needs routing:** complaints the system could not match to an office. Send each to an office or a department.

### Sign-in, dashboards and user accounts

- **One sign-in page** (`/login`) for every government user. After signing in, the account's role, district or local body, department and office decide where the person lands:
  - administrator and leads: the overall **Dashboard**;
  - department officer and supervisor: their **Department dashboard** (Electricity, Water Supply, Sanitation, Roads, Drainage …). Each has its own colour and icon, and shows open complaints, complaints still waiting for tasks, overdue work, the team's workload, the most reported problems, a 14-day chart and a map. Staff tied to one office see only that office.
  - field staff: **My tasks**.
- Administrators and leads can open any department's dashboard from **Departments → Dashboard**.
- **Users & Access** (administrator only): create accounts and set the role, district, municipality or mandal, department, office and starting password. You can also edit, disable or reset passwords. A disabled account cannot sign in, and its open tasks go back to the department.
- Closure approval, rejection and merging duplicates stay with the lead or administrator.
- Sample team accounts for Kakinada (password `Password@123`): `sup.el.kakinada@…` (supervisor) and `field1.el.kakinada@…` / `field2.el.kakinada@…` (field staff). The same pattern works for `ws`, `sn`, `rd`, and `dr` or `dra`. To add them to an existing database: `python -m app.seed --teams`.

### How a complaint is routed

1. The GPS or map location is matched against the drawn **boundaries**: district, municipality or mandal, then ward or village.
2. The AI decides the complaint type: electricity, water, roads and so on.
3. The complaint goes to the routing-enabled office of that type whose **service area contains the location**. If several do, the smallest (most local) area wins. **It is never given to the nearest office just because it is close.**
4. If no office of that type has routing switched on in that place yet, the complaint goes to the department as a whole, as before.
5. If offices of that type exist there but none covers the exact spot, or the place cannot be identified, the complaint goes to the state administrator under **Needs routing**.

Officers linked to an office see only that office's complaints and tasks, plus department-wide ones. Leads see complaints located in their area and those handled by their departments. The citizen's tracking page shows eight steps, from Complaint received to Complaint resolved, plus the office name. Employee names are not shown.

Local bodies without a drawn boundary still use the centre point and radius from `backend/app/seed.py`.

---

## 5. Database tables

`users`, `jurisdictions`, `admin_areas` (wards/villages), `departments`, `offices` (location + service area), `complaints`, `investigation_cases`, `evidence`, `agent_runs`, `department_tasks`, `task_dependencies`, `sla_records`, `approvals`, `notifications`. All have foreign keys; see `backend/app/models.py`.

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
| `GET /api/dashboard/department` · `/api/admin/users` (list, create, edit, `/{id}/password`, `/options`) | Department dashboards · user accounts (administrator) |
| `/api/admin/geo/…` (`overview`, `import/preview`, `import/check`, `import/commit`, `search`, `test-route`, `offices`, `departments`, `jurisdictions`, `areas`, `manual-review`) | Locations & Departments page (state administrator only) |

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
