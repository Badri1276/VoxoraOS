"""Tenant identity checks for automation endpoints."""

from __future__ import annotations

import hmac
import json
import os

from fastapi import Header, HTTPException, status


def tenant_id_for_request(
    tenant_id: str | None = Header(default=None, alias="X-Voxora-Tenant-Id"),
    tenant_key: str | None = Header(default=None, alias="X-Voxora-Tenant-Key"),
) -> str:
    """Resolve a tenant after checking configured tenant keys."""
    requested = (tenant_id or "default").strip()
    if not requested or len(requested) > 80:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid tenant ID.")
    raw_keys = os.getenv("VOXORA_TENANT_KEYS", "").strip()
    if not raw_keys:
        if requested != "default":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tenant authorization is not configured.")
        return requested
    try:
        keys = json.loads(raw_keys)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Tenant authorization is misconfigured.") from exc
    expected = keys.get(requested) if isinstance(keys, dict) else None
    if not isinstance(expected, str) or not tenant_key or not hmac.compare_digest(expected, tenant_key):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid tenant credentials.")
    return requested
