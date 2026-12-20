# Business-level tenant identification

VoxoraOS is login-free. A tenant ID identifies a business workspace; it does not identify a person. The existing backend authorizes tenant API calls with `X-Voxora-Tenant-Id` and `X-Voxora-Tenant-Key`.

The Next.js frontend sends requests to its same-origin `/api/backend/...` route. On the server, that route resolves the request host against `VOXORA_TENANT_DOMAINS`, looks up the matching tenant key from `VOXORA_TENANT_KEYS`, and adds both tenant headers when calling FastAPI. The browser never receives or sends a tenant key. The proxy strips incoming tenant headers and only forwards the app's known API routes. State-changing requests require an Origin matching the business host; production requires HTTPS.

## Local development

When `VOXORA_ENVIRONMENT=development`, and `VOXORA_TENANT_DOMAINS` is unset, `localhost`, `127.0.0.1`, and `::1` resolve to the existing `default` tenant. FastAPI retains its existing default-tenant development fallback when `VOXORA_TENANT_KEYS` is unset.

The Next.js local environment example is `backend/frontend/next-app/.env.local.example`. The local `.env.local` uses `VOXORA_BACKEND_URL=http://127.0.0.1:8000` and development mode.

## Production configuration

Provision environment values in the deployment platform, not in browser-visible build arguments:

- Next.js: `VOXORA_ENVIRONMENT=production`.
- Next.js: `VOXORA_TENANT_DOMAINS`, a JSON map from exact public hostnames to tenant IDs, for example `{"business.example.com":"tenant-id"}`. Use only domains routed to this VoxoraOS frontend and protected by HTTPS.
- Next.js secret manager: `VOXORA_TENANT_KEYS`, a JSON map from the same tenant IDs to independently generated random keys with at least 32 bytes.
- FastAPI secret manager: the identical `VOXORA_TENANT_KEYS` map. Keep these keys server-side and out of `NEXT_PUBLIC_*` values.
- Next.js: `VOXORA_BACKEND_URL`, pointing to a private FastAPI service or its HTTPS endpoint.
- FastAPI: `VOXORA_ENVIRONMENT=production`, explicit HTTPS `VOXORA_FRONTEND_ORIGINS`, explicit `VOXORA_TRUSTED_HOSTS`, and the existing PostgreSQL configuration.
- Reverse proxy/ingress: route each configured business hostname to Next.js, preserve the original Host header, and reject unknown hosts. Do not accept a client-supplied forwarded-host header as the tenant identity.

Generate random tenant keys with a cryptographic generator such as Python `secrets.token_urlsafe(48)`, then put the values directly into the secret manager. Do not commit the resulting values. FastAPI refuses production startup when the tenant-key map is missing, malformed, or contains a key shorter than 32 bytes. The frontend proxy fails closed when a production host has no tenant mapping or its tenant key is not configured.

## Onboarding a business

There is no tenant self-registration or tenant CRUD endpoint in the existing data model. An operator onboards a business by assigning a tenant ID, configuring its public hostname in `VOXORA_TENANT_DOMAINS`, adding a random tenant key for that ID to both service secret stores, and routing that hostname through HTTPS ingress. The business then creates its own employees and workspace records through the app. This does not create login accounts, consent, or recovery-policy defaults.

Employee, lead, call, recovery, and workflow-event APIs resolve tenant identity through the backend dependency. Knowledge sources are scoped through their employee assignments; mixed-tenant sources are excluded. Voice conversation state is keyed by tenant and conversation ID. LiveKit dispatch uses the authenticated backend tenant context, and worker employee lookup checks both employee ID and tenant ID. HMAC-protected n8n callbacks remain on their direct signed path and are not proxied by the browser BFF.

Workflow template settings are global in the current database schema. Their mutation is limited to the existing `default` tenant until settings have a tenant-scoped ownership model.
