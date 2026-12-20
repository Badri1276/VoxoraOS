import { NextRequest, NextResponse } from "next/server";
import { backendUrl, sameBusinessOrigin, tenantContext } from "@/lib/server-tenant";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

type RouteContext = { params: Promise<{ path: string[] }> };
const METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"] as const;

async function proxy(request: NextRequest, context: RouteContext): Promise<Response> {
  const method = request.method.toUpperCase();
  if (method !== "GET" && method !== "HEAD" && !sameBusinessOrigin(request)) {
    return NextResponse.json({ detail: "Invalid request origin." }, { status: 403 });
  }
  let identity;
  try {
    identity = tenantContext(request);
  } catch {
    return NextResponse.json({ detail: "Tenant routing is not configured." }, { status: 503 });
  }
  if (!identity) return NextResponse.json({ detail: "No tenant is configured for this host." }, { status: 404 });

  const { path } = await context.params;
  if (!path.length || path.some((part) => !/^[A-Za-z0-9._~-]+$/.test(part) || part === "." || part === "..")) {
    return NextResponse.json({ detail: "Not found." }, { status: 404 });
  }
  const apiPath = path.join("/");
  const appApiRoute = [
    "api/employees",
    "api/knowledge",
    "api/leads",
    "api/calls",
    "api/workflows",
    "api/livekit/token",
    "api/voice",
    "api/agent/respond",
  ].some((prefix) => apiPath === prefix || apiPath.startsWith(`${prefix}/`));
  if (
    !appApiRoute
    || /^api\/workflows\/inbound\//.test(apiPath)
    || apiPath === "api/calls/livekit/webhook"
  ) {
    return NextResponse.json({ detail: "Not found." }, { status: 404 });
  }

  let target: string;
  try {
    target = `${backendUrl()}/${apiPath}${new URL(request.url).search}`;
  } catch {
    return NextResponse.json({ detail: "Backend proxy is not configured." }, { status: 503 });
  }

  const headers = new Headers();
  for (const name of ["accept", "content-type", "if-match", "if-none-match", "range"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  headers.set("X-Voxora-Tenant-Id", identity.tenantId);
  if (identity.tenantKey) headers.set("X-Voxora-Tenant-Key", identity.tenantKey);

  try {
    const hasBody = method !== "GET" && method !== "HEAD";
    const upstream = await fetch(target, {
      method,
      headers,
      body: hasBody ? await request.arrayBuffer() : undefined,
      cache: "no-store",
      redirect: "manual",
      signal: AbortSignal.timeout(60_000),
    });
    const responseHeaders = new Headers();
    for (const name of ["content-type", "content-disposition", "cache-control", "etag", "last-modified", "retry-after"]) {
      const value = upstream.headers.get(name);
      if (value) responseHeaders.set(name, value);
    }
    responseHeaders.set("Cache-Control", "no-store");
    return new Response(method === "HEAD" || upstream.status === 204 ? null : upstream.body, {
      status: upstream.status,
      headers: responseHeaders,
    });
  } catch {
    return NextResponse.json({ detail: "Could not connect to the VoxoraOS backend." }, { status: 502 });
  }
}

export const GET = proxy;
export const HEAD = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
export function OPTIONS() {
  return NextResponse.json({ detail: "Method not allowed." }, { status: 405, headers: { Allow: METHODS.join(", ") } });
}
