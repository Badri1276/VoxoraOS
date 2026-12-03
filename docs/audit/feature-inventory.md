# VoxoraOS feature inventory

Status is based on source inspection and local checks on 2026-11-16. “Implemented” means code exists; it is not a claim of production readiness. No real-time voice conversation was run.

| Product area | Status | Evidence and gaps |
|---|---|---|
| Employee creation | Implemented | Dashboard CTA and directory action open the existing prompt-first builder; the employee form remains the single creation flow. |
| Employee directory | Implemented, basic | Search, role/language filters, grid/list view, details/edit/test links. No organization or permission scoping. |
| Employee details/edit | Implemented; browser flow partly unverified | Detail view and edit form use existing employee API. PATCH is now allowed by FastAPI CORS; a local browser-origin preflight returned 200. Employee routes returned HTTP 200, but interactive Save/Cancel/refresh persistence was not exercised in a browser during this milestone. |
| LiveKit token/session | Implemented in source | Token endpoint dispatches matching worker name and employee ID metadata; browser uses `livekit-client`. A real Cloud call and transcript event delivery remain unverified. |
| Employee-aware worker | Implemented in source | Worker loads a detached employee config snapshot and uses saved instructions/language/code-mixing/voice. Prisma, Sarvam, and Timbre remain configured. |
| Telugu-English speech treatment | Implemented with unit coverage | Targeted `te-IN` guidance and narrow BHK transformations. Five worker text tests passed. No language, provider, turn handling, preemptive generation, or timing configuration was changed in this milestone. |
| Voice testing UI | Implemented, basic | Connect, microphone enablement, remote audio playback, disconnect, loading/error states. No explicit reconnect flow, transcript view, or persisted call record. |
| Legacy HTTP voice | Present, parallel | Separate STT/LLM/TTS endpoints remain. Some are employee-aware and some use fixed voice/language defaults; this duplicates the LiveKit path. |
| Lead management | Implemented in source | Search/filter, manual create, detail/edit, status/priority/follow-up persistence, employee assignment, call relationship, and qualified/follow-up events. Automatic lead extraction runs post-call from the browser-collected transcript when Sarvam is configured. |
| Call activity | Implemented for browser LiveKit sessions | Start/finish APIs persist status, duration, employee, final transcript segments, transcript-grounded summary (Sarvam when configured, extractive fallback), outcome, and related lead. Detail/history UI includes filters and transcript. Persistence depends on the browser reaching the finish endpoint; telephony/worker-only sessions are not yet persisted. |
| Business knowledge base | Implemented in source | PDF/DOCX/TXT/CSV/Markdown extraction, chunking, local retrieval, employee assignment, UI/API, and persistence checks. |
| Workflow automation | Safe webhook foundation implemented | Durable outbox, signed HTTPS webhook delivery, idempotency key, bounded retries, retry UI, enablement controls, five n8n blueprints, and signed follow-up-due callback. n8n is not configured, so templates are not imported/active and no external execution was verified. |
| Authentication and workspaces | Missing | No user, organization/workspace, membership, authorization, or tenant scope found in the audited models/routes. |
| Usage and billing | Missing | No metering, quotas, subscriptions, payment integration, or billing routes found. |
| Production operations | Incomplete | No migration system, monitoring/alerting, CI workflow, deployment manifests, or complete automated end-to-end suite found in the audited source list. |

## Local verification snapshot

- Frontend TypeScript typecheck: passed.
- Worker speech-text unit suite: 5 passed.
- Backend unittest suite: 8 passed after provider clients and background extraction were mocked.
- Worker speech-text suite: 5 passed; worker import and read-only snapshots for all three existing employees passed.
- Frontend typecheck and production build passed. Frontend routes `/employees`, `/employees/new`, and `/employees/1` through `/employees/3` returned HTTP 200 from a temporary production server.
- PATCH CORS preflight from the configured local frontend origin returned HTTP 200 and allowed PATCH. Browser interaction testing was not completed, so successful browser Save/Cancel/refresh persistence remains unverified.
- Backend suite: 23 tests passed, including webhook signing/deduplication/retry behavior, additive schema bootstrap, call API persistence, lead CRUD, and signed follow-up callbacks.
- Frontend typecheck and production build passed with `/workflows`, `/calls`, `/calls/[callId]`, `/leads`, and `/leads/[leadId]` routes.
- Controlled FastAPI tests verified call start/finish and API detail persistence. They do not count as a real-time LiveKit call.
- No real n8n workflow or browser-controlled LiveKit call was available. The external worker file was left unchanged after its required write approval was rejected.
