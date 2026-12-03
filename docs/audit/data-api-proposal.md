# Proposed data and API evolution

This is a proposal only. No schema or API changes were made during the audit.

## Guardrails

- Add authentication and server-derived workspace authorization before exposing records or uploads to multiple businesses.
- Preserve the current employee configuration fields and LiveKit token contract while evolving them additively.
- Use versioned SQL migrations rather than relying on `create_all()` to evolve deployed tables.
- Give every write an idempotency key or a database uniqueness rule where retries can otherwise duplicate effects.
- Keep raw audio/transcripts out of logs; define retention and deletion policies for customer data.

## Candidate entities

| Entity | Purpose | Important constraints |
|---|---|---|
| Workspace | Business boundary and settings | Stable ID; plan/settings; all child records scoped to it. |
| User / Membership | Authentication and workspace roles | Unique identity; role checked on every API call; membership indexes. |
| Employee | Existing voice configuration | Add `workspace_id`; retain current fields; add optional structured persona/business-knowledge references additively. |
| CallSession | One voice interaction | Unique LiveKit room/session ID; workspace/employee references; start/end/status/outcome; retention metadata. |
| TranscriptTurn | Ordered speaker turns | Call FK, sequence number, speaker, timestamp, text; unique `(call_id, sequence)`; retention/deletion behavior. |
| Lead | Existing customer fields | Add workspace and call references; unique idempotency key or `(employee_id, conversation_id)` constraint; indexed status/time/location. |
| KnowledgeSource / Chunk | Uploaded business content and retrieval units | Workspace owner, employee association, source, parser status, deletion state, and tenant-safe retrieval index. |
| Workflow / Job | Follow-up automation | Workspace, trigger, target, delivery state, retry/idempotency key, external receipt, audit trail. |

Avoid selecting a vector store, billing provider, or scheduling platform until hosting, retention, scale, and business requirements are decided.

## Candidate API surface

1. **Authentication/workspaces:** identity/session endpoints and membership-scoped workspace APIs. Resolve access from the authenticated principal.
2. **Employees:** preserve `POST /api/employees`, `GET /api/employees`, and `PATCH /api/employees/{id}` semantics while applying authorization and workspace scope. Fix PATCH CORS for only the known frontend origins and add preflight tests.
3. **LiveKit session:** retain token issuance, but require an authorized employee; use a short TTL and include only the minimum trusted employee/session metadata.
4. **Calls:** add authorized list/detail endpoints for call sessions, transcript/summary, outcome, and associated lead. Filter and paginate server-side.
5. **Leads:** add authorized list/detail/update/status endpoints; create/update idempotently from the LiveKit path; preserve source call and provenance for extracted fields.
6. **Knowledge:** upload/status/list/delete and employee-association endpoints; retrieval should return source IDs/citations to the agent runtime.
7. **Automation:** workflow CRUD plus job status/history endpoints; callbacks and integrations must be confirmed by their external systems.

## LiveKit lead integration boundary

Preferred initial approach: keep DB ownership in FastAPI and expose a small authenticated/internal service operation for the worker to persist a validated lead tied to the verified employee and room ID. Do not let model-generated employee IDs, workspace IDs, or customer fields bypass server authorization. Validate extracted structure, preserve user-provided provenance, and make repeated turns idempotent. A direct worker DB write is possible in the current single-host setup but would deepen path/runtime coupling and should not become the multi-tenant architecture.
