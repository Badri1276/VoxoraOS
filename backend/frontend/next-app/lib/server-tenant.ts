import "server-only";

import type { NextRequest } from "next/server";

export type TenantContext = { tenantId: string; tenantKey?: string };

function isProduction(): boolean {
  return process.env.VOXORA_ENVIRONMENT === "production" || process.env.NODE_ENV === "production";
}

function parseObject(raw: string, label: string): Record<string, unknown> {
  let value: unknown;
  try {
    value = JSON.parse(raw);
  } catch {
    throw new Error(`${label} must be valid JSON.`);
  }
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new Error(`${label} must be a JSON object.`);
  }
  return value as Record<string, unknown>;
}

function tenantForHost(host: string): string | null {
  const raw = process.env.VOXORA_TENANT_DOMAINS?.trim();
  if (!raw) {
    if (isProduction()) throw new Error("VOXORA_TENANT_DOMAINS is required.");
    if (["localhost", "127.0.0.1", "::1"].includes(host)) return "default";
    throw new Error("No tenant is configured for this host.");
  }

  const configured = parseObject(raw, "VOXORA_TENANT_DOMAINS");
  const normalized: Record<string, string> = {};
  for (const [domain, tenantId] of Object.entries(configured)) {
    let parsed: URL;
    try {
      parsed = new URL(`http://${domain}`);
    } catch {
      throw new Error("VOXORA_TENANT_DOMAINS contains an invalid host.");
    }
    if (parsed.host !== domain.toLowerCase() || parsed.pathname !== "/" || parsed.username || parsed.password) {
      throw new Error("VOXORA_TENANT_DOMAINS entries must be hostnames without schemes, ports, or paths.");
    }
    if (typeof tenantId !== "string" || !/^[A-Za-z0-9][A-Za-z0-9._:-]{0,79}$/.test(tenantId)) {
      throw new Error("VOXORA_TENANT_DOMAINS contains an invalid tenant ID.");
    }
    normalized[parsed.hostname.toLowerCase()] = tenantId;
  }
  return normalized[host] ?? null;
}

function tenantKeyFor(tenantId: string): string | undefined {
  const raw = process.env.VOXORA_TENANT_KEYS?.trim();
  if (!raw) {
    if (isProduction()) throw new Error("VOXORA_TENANT_KEYS is required.");
    if (tenantId === "default") return undefined;
    throw new Error("Tenant authorization is not configured.");
  }
  const value = parseObject(raw, "VOXORA_TENANT_KEYS");
  const key = value[tenantId];
  if (typeof key !== "string" || Buffer.byteLength(key, "utf8") < 32) {
    throw new Error("Tenant credentials are not configured for this host.");
  }
  return key;
}

export function tenantContext(request: NextRequest): TenantContext | null {
  const rawHost = request.headers.get("host");
  if (!rawHost || rawHost.includes(",")) return null;
  let host: string;
  try {
    const parsed = new URL(`http://${rawHost}`);
    if (parsed.username || parsed.password || parsed.pathname !== "/") return null;
    host = parsed.hostname.toLowerCase().replace(/^\[|\]$/g, "");
  } catch {
    return null;
  }
  const tenantId = tenantForHost(host);
  if (!tenantId) return null;
  return { tenantId, tenantKey: tenantKeyFor(tenantId) };
}

export function sameBusinessOrigin(request: NextRequest): boolean {
  const origin = request.headers.get("origin");
  const host = request.headers.get("host");
  if (!origin || !host) return false;
  try {
    const parsed = new URL(origin);
    return parsed.host.toLowerCase() === host.toLowerCase()
      && (isProduction() ? parsed.protocol === "https:" : ["http:", "https:"].includes(parsed.protocol));
  } catch {
    return false;
  }
}

export function backendUrl(): string {
  const value = process.env.VOXORA_BACKEND_URL?.trim();
  if (!value) {
    if (isProduction()) throw new Error("VOXORA_BACKEND_URL is required.");
    return "http://127.0.0.1:8000";
  }
  const parsed = new URL(value);
  const hostname = parsed.hostname.toLowerCase();
  const privateIpv4 = /^10\.|^192\.168\.|^172\.(1[6-9]|2\d|3[01])\.|^127\./.test(hostname);
  const privateServiceName = !hostname.includes(".") || hostname.endsWith(".internal") || hostname.endsWith(".local") || privateIpv4;
  if (isProduction() && parsed.protocol !== "https:" && !privateServiceName) {
    throw new Error("Production VOXORA_BACKEND_URL must use HTTPS or a private service hostname.");
  }
  return value.replace(/\/+$/, "");
}
