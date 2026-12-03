# Milestones 4 and 5 implementation notes

## Workflow delivery

FastAPI writes call/lead events to `workflow_events` in the same database transaction as the corresponding mutation. The outbox uses a unique event key, sends a signed JSON envelope with `X-Voxora-Signature: sha256=…` and `Idempotency-Key`, retries transient failures up to three times, and records only generic error diagnostics. Stale dispatch claims older than five minutes can be retried after a process restart. Delivery is asynchronous and outside realtime voice turns.

The five dashboard entries are blueprints; they are not imported or enabled in an n8n instance by VoxoraOS. The dashboard reports outbox delivery and authenticated follow-up callbacks. A 2xx means the n8n webhook accepted the event; it does not claim that downstream n8n nodes completed successfully.

Configure `N8N_WEBHOOK_URL` and `N8N_WEBHOOK_SECRET` in the backend environment and restart FastAPI. HTTPS is required except for localhost development endpoints. Outbound events include lead contact fields when available, so the receiving n8n project must be access-controlled and configured to retain only necessary data. n8n can report a follow-up due event through `POST /api/workflows/inbound/follow-up-due` with an HMAC over the exact request body using the shared secret.

## Call and lead data

New tables are created by the existing `Base.metadata.create_all()` bootstrap:

- `call_records` stores unique LiveKit room IDs, employee association, observed status and duration, transcript JSON, a grounded extractive summary, outcome, and optional lead relationship.
- `workflow_events` stores the durable webhook outbox.
- `workflow_settings` stores template enablement.

The existing `leads` table receives additive `priority`, `intent`, `follow_up_at`, `notes`, and `updated_at` columns. Existing rows are retained; `updated_at` is initialized from `created_at`. No migration deletes or rewrites lead records.

The browser call screen starts a record when it receives a LiveKit token and saves final transcription segments when the caller ends or disconnects. The browser must reach the finish endpoint for the full transcript and post-call extraction. The separate worker in `D:\voxoraos-livekit-agent` was not modified because the managed filesystem rejected the required external write approval. SIP/telephony sessions and worker sessions without the browser UI are therefore not covered by this persistence path.

Call summaries use the existing Sarvam post-call analysis when configured, with an extractive transcript-only fallback. Unknown contact fields stay null. Lead extraction runs as a FastAPI post-response background task; provider failure leaves the call and transcript intact.

## API access and privacy

The current project has no authentication, role checks, or workspace scoping. The new workflow, call, and lead routes follow that existing local-product model; they are not safe to expose publicly to multiple businesses without authentication and tenant authorization. The inbound n8n follow-up callback is separately HMAC-verified. Webhook diagnostics omit transcript, phone, names, payload bodies, and provider response bodies.

## Configuration and verification limits

The inspected local environment did not contain `N8N_WEBHOOK_URL` or `N8N_WEBHOOK_SECRET`. No n8n workflow was connected or executed. The external worker edit was rejected, and browser automation was unavailable in this session. The API and database paths are covered by isolated tests, but a real-time browser-to-LiveKit conversation, microphone transcript delivery, worker-only call persistence, and downstream n8n execution remain unverified.
