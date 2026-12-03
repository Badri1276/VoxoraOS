# Automation MVP validation report

Validated 2026-11-23 in the repository checkout.

- 11 n8n workflow exports are present under `docs/automation/`.
- PowerShell `ConvertFrom-Json` parsed all 11 workflow files successfully.
- Each workflow contains a Webhook, validation/execution-log Code node, external-action HTTP Request node, Respond node, and a complete linear connection chain.
- `python -m py_compile backend/automation_schema.py backend/workflow_service.py backend/workflow_routes.py` passed.
- The existing unittest suite could not start because this environment does not have the repository dependencies installed (`fastapi` and `docx` are missing). No test result is claimed.
- No n8n URL, signing secret, CRM, calendar, enrichment, or AI credentials were available. The external action nodes use `example.invalid` placeholders and are marked `TODO_CREDENTIAL`; no downstream execution was claimed.

The existing durable outbox remains the integration boundary. It adds canonical `schema_version`, `event_id`, `event_key`, `tenant_id`, `event_type`, `occurred_at`, `source`, and `data` fields, signs requests, retries bounded failures, and records execution status.
