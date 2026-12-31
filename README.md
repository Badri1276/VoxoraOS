[README.md](https://github.com/user-attachments/files/37052372/README.md)
# VoxoraOS

An AI voice-employee platform. A business describes the role it needs, VoxoraOS turns that into a configurable AI agent, and that agent can hold a phone call in an Indian language. The call becomes a transcript, a summary and a structured lead, and the lead can drive workflow automation.

It is a working platform you can run locally: a FastAPI backend, a Next.js dashboard and an n8n workflow layer behind it.

## How it works

1. **The lead asks for a call.** The enquiry form, opened from `/request-call` in the dashboard and served by the lead-form workflow, collects name, phone, email and what the lead needs, plus a consent checkbox: "I consent to receive one automated phone call about this enquiry."
2. **The AI places the call to that number.** Submitting the form creates the lead (`POST /api/leads`) and the call authorization (`POST /api/lead-call-requests`). This is a request-triggered outbound call to a lead who asked to be called, not cold calling from a list, so before anything dials the backend checks the consent statement and its version, the E.164 phone number, the do-not-call flag and the tenant's calling-hours policy. When those pass and dispatch is enabled, the backend places the call over LiveKit SIP with the employee and the lead in the call metadata.
3. **The conversation follows the configured template.** The AI employee speaks first and follows the role, instructions, language and voice saved in its configuration, which travel with the call as `employee_id` metadata.
4. **The call is recorded.** When the call ends, its transcript turns, duration, status and outcome are saved against that lead as a call record.
5. **What is saved afterwards.** The call record keeps the transcript and a summary, and a background task extracts lead details from the conversation. The lead keeps its status, priority, follow-up date and assigned employee, and call and lead events are pushed to n8n workflows.

Cold outbound calling from a lead list is to be implemented.

## What it does

1. **Create a voice employee.** Describe the job in plain language ("follow up with real-estate enquiries, ask about budget, location and BHK"). The backend asks Sarvam's LLM to draft the role, instructions, language and code-mixing setting, and the form saves them. You then pick a voice and the STT/TTS models.
2. **Take a call.** The dashboard opens a LiveKit room for that employee and dispatches the voice agent into it with the employee and tenant in its metadata. The agent answers in the employee's saved language, voice and instructions.
3. **Keep the record.** On hang-up the call is stored with duration, outcome, transcript turns and a summary. A background task extracts lead details from the transcript.
4. **Work the lead.** Leads have status, priority, follow-up date and an assigned employee, and lead and call events are pushed to n8n workflows.

**Who it is for:** small businesses in India that run on phone calls, such as real-estate agencies qualifying enquiries, clinics booking appointments and coaching centres following up leads. The employee builder offers the ten languages the speech stack supports (`en-IN`, `hi-IN`, `bn-IN`, `mr-IN`, `gu-IN`, `pa-IN`, `kn-IN`, `te-IN`, `ta-IN`, `ml-IN`) with a code-mixing toggle, because most callers mix English with their own language.

## Features

### Voice employees
- Prompt-first builder: `POST /api/employees/draft` turns a description into a draft employee (name, role, instructions, language, code mixing) using Sarvam, then `POST /api/employees` saves it.
- Full CRUD: list, get, patch (including activate/deactivate) and delete.
- Voice catalog: `GET /api/employees/tts-options` lists Gnani Timbre `timbre-v2.5` and `timbre-v3.0` voices per language; STT is Gnani Prisma (`prisma-v2.5` / `prisma-v3.0`).

### Live call testing
- `POST /api/livekit/token` mints a short-lived (10 minute) room token for one active employee and attaches a room-agent dispatch carrying `employee_id` and `tenant_id`.
- The dashboard page `/employees/<id>/call` connects with `livekit-client`, enables the microphone, plays the agent's audio and disconnects cleanly.

### Calls
- `POST /api/calls/start` and `POST /api/calls/<call_id>/finish` persist status, duration, transcript turns, summary, outcome and the related lead. Repeat calls with the same `call_id` are treated as duplicates, not double-counted.
- Caller intent is classified from the transcript into outcomes such as `callback_requested` and `appointment_requested`.
- `GET /api/calls` and `GET /api/calls/<call_id>` back the call list and call detail pages, including the transcript.
- `POST /api/calls/livekit/webhook` accepts LiveKit's signed events to move callback jobs between `active` and `completed`.

### Leads
- Create, list with search/filter, read and patch (`/api/leads`), covering status, priority, follow-up date, employee assignment and the linked call.
- Automatic extraction: when `SARVAM_API_KEY` is set, the call-finish path asks Sarvam for structured lead fields and saves or updates the lead, emitting `lead.created` / `lead.qualified` events.

### Knowledge base
- Manual notes, FAQ pairs and document uploads (`POST /api/knowledge/upload`) for `.pdf`, `.docx`, `.txt`, `.md` and `.csv`.
- Text is extracted, chunked and stored for retrieval, and sources can be assigned to specific employees.

### Consented outbound lead calls
- `POST /api/lead-call-requests` records an authorization to call one lead: it requires a UUID `Idempotency-Key`, an E.164 phone number, the exact versioned consent statement, an active employee that owns the lead, a calling policy that permits the current time, no do-not-call flag, and a stored SIP trunk and caller ID.
- Dispatch is off by default (`LEAD_CALL_DISPATCH_ENABLED=false` and a per-tenant `lead_outbound_enabled` policy flag). See `docs/automation/lead-call-api.md`.

### Missed-call recovery
- `PUT /api/calls/recovery/policy` stores each tenant's timezone, working days and hours, SIP trunk, caller ID, SMS sender, business name, alert email and booking URL.
- `PUT /api/calls/recovery/consent` records SMS and callback consent plus do-not-call state; `GET /api/calls/recovery/jobs` reports callback job status.
- A background poller schedules one callback through LiveKit SIP when a missed call has a valid E.164 number, explicit consent, an active employee and an in-hours policy.

### Workflow automation (n8n)
- A durable outbox signs each event body with HMAC-SHA256 (`X-Voxora-Signature`) and sends an `Idempotency-Key`, with bounded retries and stored delivery state.
- Eleven workflow blueprints are registered in code and mirrored as importable n8n exports in `docs/automation/`: new lead follow-up, missed-call recovery, appointment reminders, CRM sync, callback notifications, AI lead qualification, meeting scheduling, deal momentum, CRM data quality, company enrichment and lead scoring, and AI call analysis.
- `GET /api/workflows`, `GET /api/workflows/executions`, `PATCH /api/workflows/<slug>` and a retry endpoint give the dashboard control over enablement and delivery.

### Tenant isolation
- Every data endpoint resolves a tenant from `X-Voxora-Tenant-Id` / `X-Voxora-Tenant-Key` headers, and rows carry `tenant_id`.
- The Next.js app proxies browser calls through `app/api/backend/[...path]/route.ts`, which maps the request host to a tenant server-side and adds the tenant headers. Tenant keys never reach the browser.
- Production startup refuses to run without `VOXORA_TENANT_KEYS`; local development falls back to a single `default` tenant.

### Operations
- `GET /health/live` and `GET /health/ready` for liveness and readiness.
- Alembic migrations under `backend/migrations`, applied in production by `assert_schema_current` at startup; development bootstraps the schema with `create_all`.
- Structured warnings instead of customer content in logs (see `docs/audit/current-architecture.md`).

## Tech stack

| Layer | What it uses |
|---|---|
| API | Python, FastAPI, Uvicorn, Pydantic v2 |
| Data | SQLAlchemy 2 ORM, Alembic migrations, SQLite for development, PostgreSQL (`psycopg` 3) for production |
| Voice transport | LiveKit (`livekit-api` tokens, SIP dispatch), `livekit-client` in the browser |
| Speech and language | Gnani Prisma (speech to text), Sarvam `sarvam-105b-conversations` (drafting, summaries, lead extraction), Gnani Timbre (text to speech) |
| Frontend | Next.js 16 App Router, React 19, TypeScript, Tailwind CSS 4 |
| Automation | n8n workflows, HMAC-signed webhook outbox |
| Documents | `pypdf`, `python-docx` for knowledge-base extraction |

## Repository structure

```
backend/                     FastAPI application
  main.py                    App setup, lifespan tasks, LiveKit token and legacy voice routes
  employee_routes.py         Voice employee CRUD and the prompt-to-draft builder
  knowledge_routes.py        Knowledge base CRUD and upload
  knowledge_service.py       Extraction, chunking and retrieval
  lead_routes.py             Lead CRUD
  lead_service.py            Sarvam lead extraction
  lead_call_routes.py        Consented outbound lead-call authorizations
  lead_call_service.py       Lead-call dispatch loop and SIP handoff
  call_routes.py             Call start/finish/list, recovery policy, consent, LiveKit webhook
  call_service.py            Call persistence, summary and post-call extraction
  call_recovery.py           Missed-call callback policy and dispatch loop
  workflow_routes.py         Workflow templates, executions, retries, inbound callbacks
  workflow_service.py        Outbox, signing, delivery and template registry
  livekit_sip_dispatch.py    Shared room, agent-dispatch and SIP participant creation
  tenant_security.py         Tenant header authentication
  models.py, schemas.py      SQLAlchemy models and Pydantic schemas
  database.py                Engine, session and development schema bootstrap
  schema_migrations.py       Production schema guard
  migrations/                Alembic environment and versions
  tests/                     unittest-style test suite
  requirements.txt           Python dependencies
  Dockerfile                 Backend image
  frontend/next-app/         Next.js dashboard (the active frontend)
    app/                     Routes: dashboard, employees, calls, leads, knowledge, workflows, workspace, request-call
    app/api/backend/[...path]/route.ts   Server-side proxy that adds tenant identity
    components/              Workspace UI components
    lib/                     API client, validation and server-side tenant mapping
  frontend/                  Older static HTML/JS/CSS prototype kept beside the Next.js app
docs/
  audit/                     Architecture, feature inventory, roadmap, risks, testing notes
  automation/                n8n workflow exports, example payloads, call API docs, local n8n compose file
  security/                  Tenant identification notes
  local-development.md       Local service setup and production requirements
scripts/                     Local launcher and n8n workflow generation scripts
```

## Run it locally

Prerequisites: Python 3.10 or newer (the Dockerfile uses `python:3.14-slim`), Node.js 22, and optionally n8n and a LiveKit project.

### 1. Backend API

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then fill in the keys you have
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

The API is at `http://127.0.0.1:8000`, with interactive docs at `/docs`. Check readiness at `http://127.0.0.1:8000/health/ready`. With no database URL set it creates a local SQLite file; `backend/.env.example` points at `sqlite:///./voxoraos.db`.

### 2. Dashboard

```bash
cd backend/frontend/next-app
npm install
cp .env.local.example .env.local
npm run dev
```

Open `http://localhost:3000`. The dashboard talks to the API through its own proxy route, so `VOXORA_BACKEND_URL` must point at the backend (`http://127.0.0.1:8000`).

### 3. Tests

```bash
cd backend
pip install pytest
pytest tests
```

The suite is `unittest`-style and covers migrations, tenant auth, employee-aware conversation handling, the knowledge base, lead-call authorization and dispatch gating, the call activity flow, webhook signing and retry behaviour, and the workflow/outbox path.

### 4. Optional: n8n

`docs/automation/README.md` explains the event envelope and how to import the exports. `docs/automation/local-n8n/docker-compose.yml` runs a local n8n, and `docs/local-development.md` walks through the local gateway and rescue workflows, including the shared HMAC secret.

## Configuration

Backend (`backend/.env`, from `backend/.env.example`):

| Variable | Purpose |
|---|---|
| `GNANI_API_KEY` | Gnani Prisma speech-to-text and Timbre text-to-speech |
| `SARVAM_API_KEY` | Sarvam LLM: employee drafting, call summaries, lead extraction |
| `PRISMA_MODEL` | Speech-to-text model, default `prisma-v3.0` |
| `VOXORA_DATABASE_URL` | SQLAlchemy URL; SQLite locally, `postgresql+psycopg://...` in production |
| `VOXORA_ENVIRONMENT` | `development`, `test` or `production` |
| `VOXORA_FRONTEND_ORIGINS` | Allowed CORS origins, e.g. `http://localhost:3000` |
| `VOXORA_TRUSTED_HOSTS` | Allowed `Host` headers |
| `VOXORA_DB_POOL_SIZE`, `VOXORA_DB_MAX_OVERFLOW`, `VOXORA_DB_POOL_TIMEOUT`, `VOXORA_DB_POOL_RECYCLE` | Connection pool tuning |
| `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | LiveKit project credentials |
| `LIVEKIT_AGENT_NAME`, `LIVEKIT_AGENT_DEPLOYMENT` | Worker dispatch name and deployment label |
| `LEAD_CALL_DISPATCH_ENABLED` | Master switch for outbound lead-call dispatch, default `false` |
| `N8N_WEBHOOK_URL`, `N8N_WEBHOOK_SECRET` | Outbound workflow delivery and its HMAC secret |
| `VOXORA_TENANT_KEYS` | JSON map of tenant ID to a key of at least 32 bytes; required in production |

Frontend (`backend/frontend/next-app/.env.local`, from `.env.local.example`):

| Variable | Purpose |
|---|---|
| `VOXORA_BACKEND_URL` | Backend base URL used by the server-side proxy |
| `VOXORA_ENVIRONMENT` | `development` or `production` |
| `VOXORA_TENANT_DOMAINS` | JSON map of exact host to tenant ID; localhost uses `default` when unset |
| `VOXORA_TENANT_KEYS` | Same tenant key map as the backend, server-side only |
| `NEXT_PUBLIC_LEAD_FORM_URL` | Public lead-form URL opened by `/request-call` |

Fill these in with your own keys; no credentials are stored in this repository.

## What's built

- Voice employee CRUD with the prompt-to-draft builder and voice catalog.
- LiveKit token minting with employee and tenant dispatch metadata.
- Call records with transcript, summary, outcome and lead linkage.
- Lead CRUD with Sarvam extraction from call transcripts.
- Knowledge base with PDF, DOCX, TXT, MD and CSV ingestion.
- Consented outbound lead-call authorizations with a dispatch gate that defaults to off.
- Missed-call recovery policy, consent and callback jobs.
- Signed workflow outbox, eleven n8n blueprints and delivery history.
- Multi-tenant header authentication and the server-side tenant proxy.
- Backend test suite and Alembic migrations.

## Author

Badri Narayana Cherukumalli
- GitHub: [github.com/Badri1276](https://github.com/Badri1276)
- LinkedIn: [linkedin.com/in/badri-narayana-cherukumalli-48262b290](https://www.linkedin.com/in/badri-narayana-cherukumalli-48262b290)
