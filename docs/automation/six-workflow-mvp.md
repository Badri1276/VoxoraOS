# Six workflow MVP

The first completed workflow is CRM Synchronization. Its export is `qualified-lead-crm-sync.json`. It accepts `lead.qualified`, validates the VoxoraOS envelope, builds a HubSpot batch contact upsert, and uses an n8n HTTP Header Auth credential named `HubSpot Private App Token`.

The remaining implementation order is Lead Lifecycle Automation, Call Recovery and Callback Management, Appointment Lifecycle Automation, AI Conversation Intelligence, then AI Deal Intelligence. The original generated exports remain available as reference material and have not been imported.

## Local n8n setup

1. Copy `.env.example` to `.env` in this directory and set the encryption key and basic-auth password.
2. Run `docker compose up -d` from this directory.
3. Open `http://localhost:5678`, sign in, and import `../qualified-lead-crm-sync.json`.
4. Create the `HubSpot Private App Token` HTTP Header Auth credential. Set its `Authorization` header to `Bearer <private-app-token>`.
5. Activate the workflow and set the backend `N8N_WEBHOOK_URL` to `http://localhost:5678/webhook/voxoraos/crm-synchronization` plus a shared `N8N_WEBHOOK_SECRET`.

The local image is pinned to n8n 1.82.3. The API path is HubSpot's batch contact upsert endpoint, keyed by `data.email`, so repeated qualified-lead events update the same HubSpot contact.
