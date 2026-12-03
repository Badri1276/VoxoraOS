"""Canonical VoxoraOS automation event envelope and lightweight validation."""
from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any
from uuid import uuid4

REQUIRED = {"schema_version", "event_id", "event_key", "tenant_id", "event_type", "occurred_at", "source", "data"}
E164 = re.compile(r"^\+[1-9]\d{7,14}$")


def is_valid_e164_phone(value: Any) -> bool:
    """Return whether a phone value is a usable E.164 number."""
    return isinstance(value, str) and E164.fullmatch(value.strip()) is not None


def build_event(*, event_type: str, data: dict[str, Any], event_key: str | None = None,
                tenant_id: str = "default", event_id: str | None = None,
                source: str = "voxoraos") -> dict[str, Any]:
    """Build the stable payload sent to n8n. tenant_id is explicit for future multi-tenancy."""
    return {
        "schema_version": "1.0",
        "event_id": event_id or str(uuid4()),
        "event_key": event_key or f"{event_type}:{uuid4().hex}",
        "tenant_id": tenant_id,
        "event_type": event_type,
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "data": data,
    }


def validate_event(payload: dict[str, Any]) -> tuple[bool, str | None]:
    missing = REQUIRED - payload.keys()
    if missing:
        return False, f"Missing required fields: {', '.join(sorted(missing))}"
    if payload.get("schema_version") not in (1, "1.0", "1"):
        return False, "Unsupported schema_version"
    if not isinstance(payload.get("data"), dict) or not payload.get("tenant_id"):
        return False, "tenant_id and object data are required"
    if payload.get("event_type") == "call.missed" and not is_valid_e164_phone(payload["data"].get("phone")):
        return False, "call.missed data.phone must be a valid E.164 phone number"
    return True, None
