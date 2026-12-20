# Lead-form call authorization API

`POST /api/lead-call-requests` records a lead-form call authorization. The
endpoint requires the existing tenant authentication headers and a required
UUID `Idempotency-Key`; it is not an unauthenticated public call endpoint.
It does not place a call by itself.

The server verifies that the lead and active employee belong to the authenticated
tenant, the selected employee owns the lead, the lead phone is E.164, the exact
versioned call-consent statement was affirmed, the tenant calling policy permits
the current time, the destination is not marked do-not-call, and the stored
outbound SIP trunk/caller ID and LiveKit API configuration are present. It
persists the consent statement/version and server receipt timestamp. Existing
missed-call recovery consent is used only for DNC checks, never as proof of this
form submission's consent.

Lead outbound authorization has its own per-tenant `lead_outbound_enabled`
policy flag, defaulting to `false`; it is independent of the missed-call
recovery `enabled` flag. Configure the lead flag explicitly through
`PUT /api/calls/recovery/policy`. Updating recovery settings without including
`lead_outbound_enabled` preserves its current value, so enabling recovery does
not enable lead calls (or vice versa).

Example request:

```http
POST /api/lead-call-requests
X-Voxora-Tenant-Id: <tenant-id>
X-Voxora-Tenant-Key: <tenant-key>
Idempotency-Key: 6a1cfdd5-9390-47e8-8dd5-e85c02699c4a
Content-Type: application/json
```

```json
{
  "lead_id": 123,
  "employee_id": 7,
  "consent": {
    "granted": true,
    "text": "I consent to receive one automated phone call about this enquiry.",
    "version": "lead-call-v1"
  }
}
```

Authorized response (new request is HTTP 201; an identical retry is HTTP 200):

```json
{
  "request_id": "87f4cf26-a0bc-4e11-a981-5fb479a2b771",
  "call_id": "lead-<server-generated-id>",
  "authorization_outcome": "authorized",
  "authorization_reason": null,
  "state": "authorized",
  "consent_captured_at": "<server timestamp>",
  "dispatch_enabled": false,
  "duplicate": false
}
```

Rejected authorization attempts for an existing tenant lead are recorded and
return a denied outcome; they do not create a call record or dispatch job. The
same tenant and idempotency key with a changed request body returns HTTP 409.
`GET /api/lead-call-requests/{request_id}` returns the tenant-scoped request
state.

Dispatch uses the existing LiveKit SIP path and is separately gated by
`LEAD_CALL_DISPATCH_ENABLED=true`. The gate defaults to disabled. An authorized
request remains persisted while dispatch is disabled. The worker lifecycle
routes (`/{request_id}/started` and `/{request_id}/finished`) use the same
tenant authentication; no credential bypass is provided. Do not enable dispatch
until the account-side outbound SIP trunk, Voice permissions, caller ID, and
provider route have been verified.
