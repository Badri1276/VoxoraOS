# VoxoraOS automation library

This directory contains 11 n8n workflow exports and example payloads. Every workflow starts with a Webhook node, validates the canonical VoxoraOS envelope, logs an execution, and then hands off to a clearly marked external integration placeholder. Import the files into n8n, set the webhook path to match the file name, and configure credentials in n8n (never commit credentials).

## Canonical event envelope

```json
{
  "schema_version": "1.0", "event_id": "uuid", "event_key": "stable-idempotency-key",
  "tenant_id": "default", "event_type": "lead.created", "occurred_at": "2026-11-23T00:00:00Z",
  "source": "voxoraos", "data": {"lead_id": 42}
}
```

The backend outbox signs the exact JSON body with `X-Voxora-Signature: sha256=...` and sends `Idempotency-Key: event_key`. Set `N8N_WEBHOOK_URL` and `N8N_WEBHOOK_SECRET` in `backend/.env`; HTTP is accepted only for localhost development. Each imported workflow has a `TODO_CREDENTIAL` marker where a CRM, calendar, email, enrichment, or LLM credential is required.

## Import and test

1. In n8n choose **Import from File** for each JSON in this directory.
2. Configure the Webhook node URL and credentials referenced by TODO markers.
3. Point `N8N_WEBHOOK_URL` at the desired webhook URL (or use one webhook per workflow and route by event type).
4. Start FastAPI and trigger a lead/call event, or POST the matching example payload to the webhook in n8n.
5. Check `/api/workflows/executions` for outbox status. A `delivered` status means n8n accepted the HTTP request; it does not claim downstream API success.

No external credentials were available in this repository, so downstream CRM, calendar, enrichment, and AI calls are intentionally unverified placeholders.

## Missed Call Recovery (existing live workflows)

The existing **Voxora OS Central Gateway** accepts the backend's exact-body HMAC and forwards only `call.missed` to the existing **Missed Call Rescue — Instant SMS Text-Back + Owner Alert** workflow. The Rescue webhook independently validates the raw-body HMAC using the same n8n Crypto credential, validates the canonical event, and gates SMS on explicit tenant recovery enablement, SMS consent, no opt-out, a valid E.164 customer phone, and the tenant's configured business hours. Both live workflows are kept inactive.

The backend now stores recovery consent, tenant calling policy, callback jobs, and callback outcome state in SQLAlchemy tables. `PUT /api/calls/recovery/policy` configures each tenant's IANA timezone, weekdays (Monday=0 through Sunday=6), opening/closing time, authorized LiveKit outbound SIP trunk ID/caller ID, authorized SMS sender number, business name, alert email, and booking URL. `PUT /api/calls/recovery/consent` records the customer's SMS/callback consent and do-not-call state; `GET /api/calls/recovery/jobs` reports callback job status. These routes use the existing `X-Voxora-Tenant-Id` / `X-Voxora-Tenant-Key` authentication. In production, configure `VOXORA_TENANT_KEYS`; the existing local `default` tenant fallback is not production authentication.

For a missed call with E.164 caller number, explicit callback consent, active employee, enabled in-hours policy, and configured trunk/caller ID, FastAPI durably schedules one callback attempt for 35 seconds after detection. A two-second poller dispatches through LiveKit SIP and passes the existing `tenant_id` and `employee_id` plus callback metadata to the existing agent name. Jobs have a unique tenant/event key. A transport failure during the SIP request is marked `outcome_unknown` and is not retried automatically, because LiveKit may have accepted the call before the client lost the response. LiveKit signed webhooks update `active`/`completed` lifecycle state at `POST /api/calls/livekit/webhook`.

The local `.env` did not contain `N8N_WEBHOOK_URL`, `N8N_WEBHOOK_SECRET`, or outbound SIP configuration. Configure the backend HMAC secret to match the secret stored in the n8n Crypto credential, point `N8N_WEBHOOK_URL` at the Gateway production webhook, and restart FastAPI. Configure the LiveKit signed webhook to the backend endpoint above. The LiveKit worker must pass the inbound caller number as `customer_phone` to `/api/calls/start` and support the callback dispatch metadata so the selected employee joins the outbound SIP room. The live n8n Rescue workflow has no Twilio or SMTP credentials attached. The existing worker source is outside this workspace, so it still must be checked to confirm it accepts outbound recovery dispatches and records voice-session outcomes. No real message or call was sent during this implementation.

The local `missed-call-recovery.json` is an export snapshot of the existing live Rescue workflow, not a second workflow. Export it again from n8n after any future live edits.
