# Local development infrastructure

This setup uses the existing host-run FastAPI, Next.js, and n8n services, SQLite, the separate LiveKit worker project, and the existing ngrok tunnel. The browser remains login-free: `localhost` resolves to the existing development tenant, and tenant keys stay server-side.

## Start the services

Start each service in its own terminal. These commands start services only; they do not activate n8n workflows or send messages.

### FastAPI

```powershell
Set-Location C:\Users\Admin\Downloads\VoxoraOS\backend
& .\venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

The backend loads `backend/.env`. With `VOXORA_DATABASE_URL` unset, it uses the existing `backend/voxoraos.db`. The local `.env.example` uses a relative SQLite URL; from the `backend` directory this resolves to `backend/voxoraos.db`. Do not point development at a production database. Readiness can be checked at `http://127.0.0.1:8000/health/ready`.

### Isolated idempotency backend for workflow tests

The local Rescue workflow calls the idempotency API on `http://127.0.0.1:8001`. The isolated launcher uses only the existing `backend/voxoraos_idempotency_test_20261203.db` file and refuses to fall back to the main database. Start it only when port 8001 is free:

```powershell
Set-Location C:\Users\Admin\Downloads\VoxoraOS
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-local-workflow-test-backend.ps1
```

This leaves the main backend on port 8000 bound to loopback and keeps synthetic idempotency claims out of `backend/voxoraos.db`. The isolated process binds only to loopback on port 8001; do not add it to the public ngrok tunnel. Readiness is `http://127.0.0.1:8001/health/ready`.

At the latest inspection, port 8001 already had a healthy Uvicorn listener. Its command line showed the port but not the runtime database setting, so the launcher correctly refused to start a duplicate. Verify that listener's `VOXORA_DATABASE_URL` points to the isolated file before reusing it.

### Next.js frontend

```powershell
Set-Location C:\Users\Admin\Downloads\VoxoraOS\backend\frontend\next-app
npm.cmd run dev
```

The server-only `backend/frontend/next-app/.env.local` should contain `VOXORA_ENVIRONMENT=development` and `VOXORA_BACKEND_URL=http://127.0.0.1:8000`. The existing local setup maps `localhost` to the `default` tenant when no `VOXORA_TENANT_DOMAINS` map is set. Do not put tenant keys in `NEXT_PUBLIC_*` variables.

### n8n

The existing n8n answers on `http://127.0.0.1:5678/healthz`. The current ngrok inspector maps its existing public tunnel to `localhost:5678`; keep that tunnel and URL unchanged. The ignored `docs/automation/local-n8n/.env` contains a local-only copy of the backend `N8N_WEBHOOK_SECRET` for credential setup. The running n8n process does not need environment access to this secret.

Import the two JSON files through the existing n8n editor: `workflows/voxoraos-central-gateway.local.json` and `workflows/missed-call-rescue-intercepted.local.json`. They use distinct local webhook paths and are inactive. Create a separate local n8n Crypto credential and assign it to the Gateway node `Calculate Raw Body HMAC` and the Rescue nodes `Verify Backend Signature` and `Calculate Backend Idempotency HMAC`. Use the same HMAC secret as backend `N8N_WEBHOOK_SECRET`; do not overwrite or reuse the production `Crypto account`. The exports have no Twilio, Gmail, SMTP nodes, or provider credentials. The Rescue workflow calls `http://127.0.0.1:8001/api/workflows/inbound/missed-call-idempotency/claim`. The Gateway forwards the original signed body to `http://127.0.0.1:5678/webhook/voxoraos/missed-call-rescue-local`.

### LiveKit worker

The worker source and virtual environment are in the separate `D:\voxoraos-livekit-agent` project. Start its local development process with the repository wrapper:

```powershell
Set-Location C:\Users\Admin\Downloads\VoxoraOS
.\scripts\start-local-livekit-worker.ps1
```

The wrapper supplies the absolute backend path through `VOXORA_BACKEND_DIR` and uses the LiveKit development deployment name `local-dev` for the process. It does not change the worker project or its `.env`. The backend and worker must have matching LiveKit configuration. This uses the already configured LiveKit service; no local LiveKit server is included in this repository.

## Event delivery and end-to-end test blockers

The backend sends outbox events to `http://127.0.0.1:5678/webhook/voxoraos/events` and signs them with `N8N_WEBHOOK_SECRET`. The local Gateway webhook path is `voxoraos/events`, and its Rescue forward path matches the local Rescue webhook. The local workflow exports do not use environment-variable access in Code nodes. No production workflow is modified or activated. Do not execute a test until the local idempotency service database configuration is confirmed.

The current main development database has no recovery policy or consent record for the `default` tenant. This setup does not create either. Until legitimate tenant policy and explicit customer consent are configured through the existing backend APIs, the normalizer/outbox path will fail closed for SMS; the synthetic workflow mock can still verify validation and duplicate suppression without delivery.

The existing tenant hostname mapping remains authoritative: development without a hostname map uses the default tenant; when testing a named tenant, map an exact local host to its configured tenant on the Next.js server and configure the corresponding backend tenant key through environment secrets. No business tenant, policy, consent, domain, or tenant ID is created by this setup.

## Production deployment requirements

Production deployment has not been configured by these local instructions. Before deployment, choose and provision the hosting environment; configure an HTTPS public hostname and ingress; use PostgreSQL with durable backups; set explicit trusted hosts and HTTPS frontend origins; configure exact hostname-to-tenant mappings and matching tenant keys in Next.js and FastAPI secret stores; set the same HMAC secret for backend and n8n Gateway; persist n8n state and set its encryption key in a secret manager; and provision LiveKit, n8n, and messaging credentials. No provider, domain, tenant ID, or secret is assumed here.
