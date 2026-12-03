# VoxoraOS current architecture

Audit date: 2026-11-16. This describes the files currently present in the working tree. It does not certify a production deployment, real-time LiveKit call, or downstream n8n execution.

## System map

```mermaid
flowchart LR
  Browser[Next.js workspace<br/>livekit-client] -->|Employee, Knowledge, Call, Lead, Workflow APIs<br/>LiveKit token| API[FastAPI backend]
  API --> DB[(SQLAlchemy database<br/>SQLite by default)]
  API -->|signed room token<br/>employee_id dispatch metadata| LK[LiveKit Cloud]
  LK --> Worker[LiveKit Python worker]
  Worker -->|SessionLocal + Employee snapshot| DB
  Worker --> STT[Gnani Prisma STT]
  Worker --> LLM[Sarvam LLM]
  Worker --> TTS[Gnani Timbre TTS]
  STT --> Worker
  LLM --> Worker
  TTS --> Worker
  Worker --> LK
  Browser -->|legacy HTTP audio routes| API
  API -->|Durable signed webhook outbox| N8N[n8n, optional]
```

## Frontend

- The active workspace is `backend/frontend/next-app`, using Next.js App Router, React, TypeScript, `livekit-client`, and centralized CSS variables in `app/globals.css`.
- `AppShell` wraps the application in `EmployeeProvider`; the provider fetches the employee list through `lib/api.ts` and exposes reload/update helpers.
- Routes cover overview, employee directory, employee creation, employee details/editing, and a per-employee LiveKit test page.
- The call page requests `/api/livekit/token`, connects a `Room`, enables the microphone, attaches subscribed audio tracks, and disconnects on cleanup.
- A separate older frontend (`backend/frontend/index.html`, `app.js`, `styles.css`) remains beside the Next.js app. Confirm which one is intended for deployment and avoid maintaining parallel product surfaces.

## Backend and data

- FastAPI is assembled in `backend/main.py`. Its lifespan calls `create_database()` and creates a shared asynchronous HTTP client.
- `backend/database.py` creates one SQLAlchemy engine and `SessionLocal`. SQLite is the default; `VOXORA_DATABASE_URL` can override it. `Base.metadata.create_all()` is the current schema bootstrap; there are no migration files in the audited tree.
- `backend/models.py` defines `Employee`, `Lead`, `CallRecord`, `WorkflowEvent`, and `WorkflowSetting`, plus Knowledge Base sources/chunks. `database.create_database()` creates new tables and performs additive column bootstrap for existing leads.
- `backend/employee_routes.py` implements employee create/list/update. Lead and call routes provide searchable CRUD/detail records. Workflow routes expose template controls, delivery history, retries, and an HMAC-verified follow-up callback. The APIs do not enforce user/workspace authorization.
- `/api/livekit/token` validates an employee ID, checks required LiveKit settings, creates a short-lived room token, and dispatches the configured agent with the employee ID in metadata. The API and worker use `voxora-employee` as the default dispatch name.

## LiveKit worker and providers

- The worker is maintained separately at `D:\voxoraos-livekit-agent`; it is not inside this Git working tree.
- `agent.py` imports the existing backend `SessionLocal` and `models.Employee` after adding `VOXORA_BACKEND_DIR` to `sys.path`. `employee_for_job()` validates dispatch metadata and returns a frozen `EmployeeConfig` snapshot before closing the session.
- The worker registers `voxora-employee` by default, configures Gnani STT with the saved employee language, Sarvam LLM, and Gnani Timbre TTS with saved employee voice/language. It retains endpointing, preemptive generation, a shutdown callback, and an employee-specific greeting.
- `speech_text.py` adds Telugu-only, code-mixing-only LLM guidance and narrow BHK text transformations. Its diagnostic transform logs allowlisted phrase markers rather than arbitrary utterance content.
- `agent.py` emits only allowlisted diagnostic phrase markers for final user transcripts. The legacy HTTP conversation endpoint logs stage duration and text character counts without transcript or generated customer content. Provider, turn-handling, preemptive-generation, and shutdown behavior were left unchanged during this logging fix.

## Post-call workflows and activity

The browser call page creates a call record from the LiveKit room ID and collects final transcription segments. On end/disconnect it persists status, duration, transcript, outcome, and a grounded extractive summary. FastAPI performs optional Sarvam lead extraction in a post-response background task, links the lead, and inserts outbox events. This path depends on the browser reaching the finish endpoint. The external worker was left unchanged; worker-only/SIP calls are not captured.

Workflow events use a persistent outbox, HMAC-signed HTTPS requests, stable idempotency keys, bounded retries, and sanitized diagnostics. The five dashboard workflows are setup blueprints. No n8n URL/secret was configured locally, so no real n8n execution was verified.

## Parallel legacy voice path

`backend/main.py` still exposes `/api/voice/transcribe`, `/api/voice/speak`, `/api/voice/echo`, `/api/voice/conversation`, and `/api/agent/respond`. These paths call Prisma/Sarvam/Timbre independently of LiveKit. The legacy `/api/voice/speak` path uses fixed Hindi and a fixed voice; the employee-aware conversation path uses saved voice/language. Lead extraction is connected to legacy conversation processing, but the LiveKit worker has no lead-persistence tool/service connection in its current entrypoint.

## Configuration boundaries

Configuration is read through environment variables. Relevant names found in source include `VOXORA_DATABASE_URL`, `VOXORA_FRONTEND_ORIGINS`, `VOXORA_BACKEND_DIR`, `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `LIVEKIT_AGENT_NAME`, `GNANI_API_KEY`, `SARVAM_API_KEY`, and `PRISMA_MODEL`. No `.env` files were read or changed, and no values were reported.

## Repository state caveat

The working tree contains many modified and untracked application files from work predating this stabilization milestone. The milestone changes are limited to `backend/main.py`, `backend/tests/test_employee_aware_conversations.py`, the external worker's `agent.py`, and the audit documents. No database records or environment files were changed.
