# VoxoraOS testing strategy

## Current verification

### Milestones 4 and 5

- Backend `python -B -m unittest discover -s tests -v` — 23 tests passed. This includes signed n8n delivery, outbox deduplication and bounded retries, additive migration, lead search/update, call start/finish/detail, and signed follow-up callbacks.
- Frontend `npm.cmd run typecheck` and `npm.cmd run build` — passed. Build includes `/workflows`, `/calls`, `/calls/[callId]`, `/leads`, and `/leads/[leadId]`.
- `N8N_WEBHOOK_URL` and `N8N_WEBHOOK_SECRET` were absent from the inspected local environment. No real n8n workflow was available to execute.
- No real-time browser-to-LiveKit call was run. Browser control was unavailable; local API tests do not verify microphone, transcription delivery, or worker shutdown persistence.
- The external worker change was not applied because the required write approval was rejected. Browser-mediated call persistence is implemented; worker/telephony-only calls are not persisted by this version.
- No production/customer records were changed for these checks.

Commands and checks run during the stabilization milestone:

- `backend\venv\Scripts\python.exe -B -m unittest discover -s tests -v` — 8 tests passed. The voice tests use an injected mock HTTP client and patched background lead extraction; no provider network calls are part of the passing run.
- `D:\voxoraos-livekit-agent\.venv\Scripts\python.exe -B -m unittest discover -s tests -v` — 5 speech-text tests passed.
- Worker import and read-only employee snapshot lookup for three existing employees — passed.
- `npm.cmd run typecheck` and `npm.cmd run build` — passed.
- Python syntax validation for backend source — passed.
- CORS preflight for `PATCH` from the local frontend origin — HTTP 200; `PATCH` present in allowed methods.
- Temporary frontend production routes `/employees`, `/employees/new`, `/employees/1`, `/employees/2`, and `/employees/3` — HTTP 200.
- Browser Save/Cancel/refresh interactions were not completed. A real-time browser-to-LiveKit voice call was not tested.

Provider smoke scripts (`backend/test_tts.py`, `backend/sarvam_test.py`) were not run because they may make external provider calls.

## Required test layers

### Backend unit and contract tests

- Employee create/list/patch validation, unknown IDs, empty patch, unchanged patch, timestamps, and complete response schema.
- CORS preflight for allowed frontend origins and `PATCH`; reject unapproved origins (the allowed-origin PATCH case now has coverage).
- LiveKit token behavior: missing config, unknown employee, minimum grants, TTL, matching default agent name, and employee ID metadata. Never assert or print the JWT itself.
- Lead extraction parsing, malformed output, missing fields, prompt provenance, idempotent retries, unique-constraint races, and provider failure.
- Authentication, workspace isolation, role authorization, pagination, rate limits, and PII redaction as these are added.

### Worker tests

- Import/startup configuration without exposing settings; positive/invalid dispatch metadata; employee-not-found behavior; immutable employee snapshot after session close.
- Provider constructors receive the employee's language/voice and expected credentials by dependency injection (assert only presence/identity of test sentinels; never print values).
- Greeting contains configured name/role/language; code-mixing changes only for supported configured cases.
- Turn handling, interruption/preemptive behavior, shutdown callback, and safe logging.
- Telugu transformations across stream chunk boundaries and negative cases for unrelated numbers/property text.

### Frontend tests

- Form validation, unchanged-value no-op, changed-fields-only payload, duplicate-submit prevention, provider replacement, Cancel no-request behavior, API-error draft retention, and employee-switch reinitialization.
- Real browser checks for light/dark themes and narrow viewport, keyboard access, focus/error announcements, loading and empty/error states.
- Test with an isolated API fixture/test database; do not mutate real customer records for routine UI tests.

### End-to-end and live voice

- CI integration test with test database and fake providers should cover employee creation -> token request -> dispatched worker configuration -> call/lead persistence -> call activity.
- Use LiveKit agent debugging/simulations in an isolated test project for speech turn-taking, interruption, latency, regional language/code-mixing, missing configuration, and provider outages.
- A real-time voice claim requires a successful browser-to-LiveKit session with microphone/audio and worker logs validated. Text tests, token issuance, or direct API requests alone do not qualify.

## Test harness safety requirements

- Inject provider clients; do not patch a global API key and allow background work to outlive that patch.
- Fail tests on unmocked outbound network access.
- Enter FastAPI `TestClient` as a context manager when lifespan state is required, and close background tasks deterministically.
- Never log request bodies, raw transcripts, tokens, audio, or provider error payloads in tests or CI artifacts.
