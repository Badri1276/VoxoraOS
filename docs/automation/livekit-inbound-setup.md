# LiveKit inbound SIP setup

The worker bridge consumes a dispatch with this trusted metadata shape:

```json
{"direction":"inbound_sip","tenant_id":"<tenant>","employee_id":1,"business_number":"<E.164 business number>"}
```

The business-number mapping must be configured by the operator for each business
number. Do not put a tenant API key in dispatch metadata. The worker verifies
the active employee belongs to the supplied tenant and checks that LiveKit's
`sip.trunkPhoneNumber` matches `business_number` before it starts the call
record. It reads the caller from `sip.phoneNumber` and accepts only a valid
E.164 value.

## Local configuration helper

Install/use the LiveKit SDK from the worker virtual environment and set these
in that worker process environment:

- `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`
- `LIVEKIT_AGENT_NAME=voxora-employee`
- `LIVEKIT_AGENT_DEPLOYMENT=local-dev` when targeting the local worker started
  by `scripts/start-local-livekit-worker.ps1`
- `VOXORA_BACKEND_API_URL=http://127.0.0.1:8000` for a backend reachable from
  that worker host
- `VOXORA_TENANT_KEYS` as the same tenant-key JSON mapping configured for the
  backend when tenant-key authentication is enabled. In development, the
  existing `default` tenant fallback remains usable if no mapping is set.

Supply `VOXORA_LIVEKIT_INBOUND_CONFIG` as JSON via a secret-aware local
environment mechanism. Required fields: `trunk_name`, `business_number`,
`tenant_id`, `employee_id`, and Twilio Elastic SIP `allowed_addresses` from
the provider's published signaling IP ranges for the selected edge. Twilio
Elastic SIP inbound does not support the LiveKit username/password inbound
trunk authentication mode. Do not configure username/password for this
connection. Keep unrelated provider credentials out of command history and
files committed to the repository.

From the worker's Python environment, run:

```powershell
python C:\Users\Admin\Downloads\VoxoraOS\scripts\configure_livekit_inbound.py
```

This validates and prints a redacted plan. Add `--apply` only after the LiveKit
project, provider trunk, business number, employee mapping, and provider-side
routing have been verified. It creates a LiveKit inbound trunk and an
individual-room dispatch rule targeting the named agent, with caller number
visible and explicit tenant/employee/business-number metadata. It does not
provision a phone number or configure the carrier's forwarding destination.

## Call lifecycle boundary

When the worker joins a SIP participant, it starts the existing FastAPI call
record with the SIP caller number and finishes it as `completed` after the AI
session. Startup failure is recorded as `failed`; backend record creation
failure closes the session. The worker cannot see a caller who hangs up before
LiveKit dispatches a job, or when no worker is available. Correctly reporting
those calls as `missed` requires an authenticated provider status callback
adapter. After verifying the selected provider's signature according to its
documentation, that adapter must map the called business number to trusted
tenant and employee configuration, derive a stable opaque call ID from the
provider call ID, and use the existing tenant-authenticated
`/api/calls/start` and `/api/calls/{call_id}/finish` endpoints. It should
submit `status: "missed"` only for a documented no-answer/unanswered outcome
and include the validated caller number. The existing finish route then
performs the recovery-policy/consent enrichment and queues the canonical
`call.missed` event through the durable outbox. Start/finish are idempotent
for the scoped call ID. Twilio documents status callbacks for Programmable
Voice, while Elastic SIP Trunking callbacks must be handled by the SIP
infrastructure receiving signaling. That means this worker integration alone
cannot detect pre-answer endings on the Elastic SIP path. No SIP lifecycle
observer or provider format is implemented here. Until one is configured,
pre-answer missed-call recovery events cannot be guaranteed.

LiveKit trunk and dispatch resources are external configuration; this helper
was not run with `--apply` during implementation.
