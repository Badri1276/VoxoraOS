# VoxoraOS prioritized implementation roadmap

The roadmap preserves the LiveKit + Prisma + Sarvam + Timbre path. Do not broaden customer-data features before closing the security and persistence foundations.

## Milestone 0 — unblock and protect the current core

- Allow the intended frontend origins to call the existing PATCH endpoint; add a regression test for the preflight and update flow.
- Remove raw transcript, response, and TTS-text logging from both runtimes. Keep correlation IDs, stage timings, provider status, and safe allowlisted diagnostics only.
- Make provider tests hermetic: inject mock clients for all provider calls, make unexpected network access fail, and keep background tasks inside test lifetimes.
- Add backend employee CRUD contract tests and a UI Save/Cancel/API-failure test suite.
- Confirm the canonical frontend and canonical voice runtime. Keep legacy endpoints only with explicit compatibility tests until a planned removal.

## Milestone 1 — authenticate and isolate businesses

- Add user identity, business/workspace, membership, role, and authorization checks before public exposure.
- Scope employees, leads, calls, and knowledge assets to a workspace. Enforce ownership server-side; never trust a workspace identifier supplied only in request data.
- Add migrations and a backup/upgrade procedure before changing persistent schemas.
- Add rate limits and upload/input limits to externally reachable routes.

## Milestone 2 — complete the voice-to-business workflow

- Connect the LiveKit worker to a trusted, idempotent lead service using the verified employee identity and room/conversation ID.
- Persist call lifecycle, transcript turns, summary, extracted fields, outcome, and provider error metadata with explicit PII retention rules.
- Add a call activity UI with search, employee/time/outcome filters, transcript/summary display, and lead review.
- Add tested reconnect, disconnect, provider failure, and graceful session-shutdown behavior.

## Milestone 3 — business knowledge

- Add authorized document upload, file validation, parsing, chunking, and source tracking.
- Associate knowledge sources with a workspace and selected employees.
- Add retrieval with citations/source references and a clear no-answer path. Never present unsupported facts as listing availability.
- Add deletion/retention controls and tests for tenant isolation before enabling uploads broadly.

## Milestone 4 — follow-up automation

- Build explicit workflow definitions and queued jobs with idempotency, retries, audit history, and human approval where needed.
- Integrate only selected external channels (CRM, email/SMS, calendar) after account connection and workspace authorization exist.
- Report success only after the external system confirms it.

## Milestone 5 — SaaS operations

- Add usage measurement and plan limits, then billing only after product usage definitions are stable.
- Add structured observability, alerts, dashboards, backups, restore drills, deployment/rollback manifests, and documented incident procedures.
- Run real voice acceptance tests in an isolated test workspace and simulations before each worker release.

## Exit criteria per milestone

Each milestone needs acceptance criteria, data-migration/rollback notes when applicable, test evidence, modified-file list, known limitations, and an explicit decision about whether the next milestone is safe to begin. Public deployment and paid-service purchases remain approval-gated.
