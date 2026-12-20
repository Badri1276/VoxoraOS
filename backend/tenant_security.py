"""Tenant identity checks for automation endpoints."""

from __future__ import annotations

import hmac
import json
import os
import re

from fastapi import Header, HTTPException, status


_TENANT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,79}$")


def load_tenant_keys(*, production: bool | None = None) -> dict[str, str]:
    """Load and validate tenant credentials without logging their values."""
    raw_keys = os.getenv("VOXORA_TENANT_KEYS", "").strip()
    is_production = (
        os.getenv("VOXORA_ENVIRONMENT", "development").strip().lower() == "production"
        if production is None
        else production
    )
    if not raw_keys:
        if is_production:
            raise RuntimeError("Production requires VOXORA_TENANT_KEYS.")
        return {}
    try:
        keys = json.loads(raw_keys)
    except json.JSONDecodeError as exc:
        raise RuntimeError("VOXORA_TENANT_KEYS must be a JSON object.") from exc
    if not isinstance(keys, dict) or not keys:
        raise RuntimeError("VOXORA_TENANT_KEYS must be a non-empty JSON object.")
    for tenant, key in keys.items():
        if not isinstance(tenant, str) or not _TENANT_ID.fullmatch(tenant):
            raise RuntimeError("VOXORA_TENANT_KEYS contains an invalid tenant ID.")
        if not isinstance(key, str) or len(key.encode("utf-8")) < 32:
            raise RuntimeError("Every VOXORA_TENANT_KEYS value must contain at least 32 bytes.")
    return keys


def validate_tenant_auth_configuration() -> None:
    """Fail production startup when tenant authentication is not provisioned."""
    load_tenant_keys()


def tenant_id_for_request(
    tenant_id: str | None = Header(default=None, alias="X-Voxora-Tenant-Id"),
    tenant_key: str | None = Header(default=None, alias="X-Voxora-Tenant-Key"),
) -> str:
    """Resolve a tenant after checking configured tenant keys."""
    requested = (tenant_id or "default").strip()
    if not requested or not _TENANT_ID.fullmatch(requested):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid tenant ID.")
    try:
        keys = load_tenant_keys()
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Tenant authorization is misconfigured.") from exc
    if not keys:
        if requested != "default":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tenant authorization is not configured.")
        return requested
    expected = keys.get(requested)
    if (
        not isinstance(expected, str)
        or not tenant_key
        or not hmac.compare_digest(expected.encode("utf-8"), tenant_key.encode("utf-8"))
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid tenant credentials.")
    return requested
