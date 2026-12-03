# VoxoraOS technical debt and risk report

Audit date: 2026-11-16. No credentials or `.env` values were reported.

## Milestones 4 and 5 additions

- n8n is not configured locally. Dashboard templates are blueprints; no external workflow has been imported or executed. Webhook 2xx records indicate event acceptance only, not downstream workflow success.
- Call persistence is currently driven by the browser’s LiveKit call page and depends on the page reaching FastAPI after disconnect. The separate worker and SIP/telephony paths do not persist their calls because the external worker file was not writable in this environment.
- Call summaries use Sarvam during post-call analysis when configured, with an extractive transcript-only fallback if provider output is unavailable.
- Call, lead, employee, and workflow routes still lack authentication and tenant authorization. Do not expose this API as a public multi-business service until access control is implemented.

## Critical / release blockers

1. **Unauthenticated customer and employee APIs.** Employee and lead routes have no authentication, workspace ownership checks, or authorization. Lead responses include contact and property data. Do not expose these endpoints publicly until access control and tenant scoping are in place.
2. **Customer-content logging was reduced in this milestone.** The LiveKit worker now logs allowlisted diagnostic markers; legacy voice diagnostics log lengths/timing rather than transcript or generated text. Review future diagnostics and retention policy before production.
3. **Browser employee editing needs an interactive verification pass.** FastAPI now allows `PATCH`; a local browser-origin preflight returned HTTP 200. The actual browser Save/Cancel/refresh flow was not exercised during this milestone.

## High

4. **Two conversation runtimes.** The LiveKit worker is used by the current web voice-test UI, while legacy HTTP endpoints run independent STT/LLM/TTS and conversation storage. Behavior, language defaults, logs, latency, and lead capture can diverge.
5. **LiveKit calls do not persist leads.** Lead extraction is invoked by legacy conversation paths. The LiveKit worker has no corresponding trusted backend service/tool for saving a lead, so the principal call path does not complete the lead-management loop.
6. **Transient, unbounded legacy conversation state.** `conversation_store` and employee bindings are process-local dictionaries. They are lost on restart, are not shared between replicas, and have no visible expiry/size bound.
7. **Lead upsert is not concurrency-safe.** The code queries by employee/conversation and then inserts or updates, but the schema has no unique constraint on that pair. Concurrent turns can create duplicate leads.
8. **Provider tests previously escaped their mocks; current test paths are isolated.** The backend tests now inject a mock provider client and patch lead extraction/background work. Eight backend tests pass without provider calls. Consider adding a fail-closed outbound-network guard to the suite.
9. **Database evolution is unmanaged.** Startup calls `Base.metadata.create_all()`; no migration history was found. This does not safely upgrade existing schemas as product data evolves.

## Medium

10. **Duplicate lead-processing function.** `process_conversation_lead` is defined twice in `backend/main.py` with the same body; the later definition shadows the earlier one.
11. **Inconsistent legacy TTS behavior.** `/api/voice/speak` uses fixed Hindi/voice settings, while the employee-aware path and LiveKit worker use saved employee settings.
12. **Worker deployment is coupled to a local backend path.** `VOXORA_BACKEND_DIR` and the backend import path are required at worker startup. This is workable for a single host but fragile for separate containers/hosts and complicates packaging.
13. **Limited frontend automation.** Next scripts provide build and typecheck but no frontend unit/e2e script was found. API, provider-state, accessibility, and dark/mobile flows lack automated coverage.
14. **Voice coverage is mostly text-transform unit tests.** No worker import/session test covers dispatch metadata, dynamic employee configuration, greeting, provider construction, or shutdown cleanup.
15. **Parallel legacy frontend.** Static `backend/frontend` files coexist with the Next app. A canonical deployed frontend should be explicit to avoid fixes landing in an unused surface.

## Audit boundaries

- The user-reported three successful employee conversations were not reproduced during this audit.
- No production database records were inspected or changed.
- No employee records were changed during this stabilization milestone.
- No credentials or `.env` files were read or modified. Backend source and tests were updated; no frontend files were changed.
- Existing worker provider and latency-related behavior was preserved.
